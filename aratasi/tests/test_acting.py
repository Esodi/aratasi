# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Whether a figure moves like a person when the assistant tells it to: measured on its skin and its bones, not on what
the tool says about itself.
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
from ui_aratasi import motion
from ui_aratasi.assistant import acting, skeleton, tools

scene = bpy.context.scene


def run(tool, /, **arguments):
    text, picture, bad = tools.run(tool, arguments)
    if bad:
        raise AssertionError("{:s}: {:s}".format(tool, text))
    return text, picture


def act(**arguments):
    return run("act", name="Man", **arguments)[0]


def refused(tool, /, **arguments):
    text, _picture, bad = tools.run(tool, arguments)
    return bad and text


def box(name, size, at):
    run("add_object", shape="CUBE", name=name, size=size, location=at)


def rig():
    return skeleton.of(bpy.data.objects["Man"])


def joint(name, frame, tail=False):
    scene.frame_set(int(frame))
    bone = rig().pose.bones[name]
    return rig().matrix_world @ (bone.tail if tail else bone.head)


def last():
    return acting.last_frame(rig())


def skin(frame, chosen=None):
    """The points of the skin in the scene."""
    scene.frame_set(int(frame))
    obj = bpy.data.objects["Man"]
    seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = seen.to_mesh()
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    seen.to_mesh_clear()
    points = points.reshape(-1, 3)
    points = points if chosen is None else points[chosen]
    into = np.array(obj.matrix_world)
    return points @ into[:3, :3].T + into[:3, 3]


def skeleton_fits():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    box("Ground", [30, 30, 0.1], [0, 0, -0.05])
    run("add_person", kind="MAN", name="Man", height=1.8)
    run("add_object", shape="CUBE", name="Hat", size=[0.2, 0.2, 0.1], location=[0, 0, 1.84])
    before = skin(1)
    skeleton.give(bpy.data.objects["Man"])
    rig().data.pose_position = 'REST'
    away = np.linalg.norm(skin(1) - before, axis=1).max()
    rig().data.pose_position = 'POSE'
    check("a skeleton does not change how a figure stands", rig() is not None and away < 0.002, away)
    run("act", name="Man", motion="BREATHE", seconds=1, together=["Hat"])
    trunk = (np.abs(before[:, 0]) < 0.12) & (before[:, 2] < 1.0)
    away = np.linalg.norm(skin(1, trunk) - before[trunk], axis=1).max()
    check("it breathes without leaving its place", away < 0.03, away)


def walking():
    soles = np.nonzero(skin(1)[:, 2] < 0.012)[0]
    first = last()
    act(motion="WALK", to=[0, -3, 0])
    end = joint("hips", last())
    check("it walks to where it was sent", math.hypot(end.x, end.y + 3) < 0.12, end)
    lowest, slid = [], 0.0
    before = None
    sides = {side: soles[skin(1, soles)[:, 0] * (1 if side == "L" else -1) > 0] for side in "LR"}
    for frame in range(first + 6, last() - 4, 2):
        feet = {side: skin(frame, chosen) for side, chosen in sides.items()}
        lowest.append(min(points[:, 2].min() for points in feet.values()))
        if before is not None:
            for side, points in feet.items():
                flat = points[:, 2].max() < 0.02 and before[side][:, 2].max() < 0.02  # Flat on the ground in both moments.
                if flat:
                    slid = max(slid, float(np.linalg.norm(points[:, :2].mean(axis=0) - before[side][:, :2].mean(axis=0))))
        before = feet
    check("a foot is always on the ground, and never in it", -0.02 < min(lowest) and max(lowest) < 0.02, (min(lowest), max(lowest)))
    check("a foot that stands does not slide", slid < 0.01, slid)
    hat = bpy.data.objects["Hat"].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation
    scene.frame_set(last())
    hat = bpy.data.objects["Hat"].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation
    check("what it wears goes along", abs(hat.y + 3) < 0.25 and hat.z > 1.7, hat)
    check("both arms swing against the legs", _swings(first, last()))


def _swings(first, end):
    """In the middle of the walk, the hand on one side is in front whenever the foot on that side is behind."""
    right = 0
    frames = range(first + (end - first) // 4, end - (end - first) // 4, 2)
    for frame in frames:
        hand, foot, hips = joint("hand.L", frame), joint("foot.L", frame), joint("hips", frame)
        right += (hips.y - hand.y) * (hips.y - foot.y) < 0 or abs(hips.y - foot.y) < 0.12
    return right >= 0.8 * len(frames)


def around_things():
    box("Block", [1, 1, 1], [0, -5, 0.5])
    first = last()
    act(motion="WALK", to=[0, -7, 0])
    nearest = min(max(abs(p.x) - 0.5, abs(p.y + 5) - 0.5) for p in (joint("hips", f) for f in range(first, last(), 3)))
    check("it goes around what stands in its way", nearest > 0.1, nearest)
    check("and still arrives", (joint("hips", last()) - Vector((0, -7, joint("hips", last()).z))).length < 0.12)
    end = last()
    told = refused("act", name="Man", motion="WALK", to=[0.1, -5, 0])
    check("it does not walk into a thing", "Block stands where" in told and "next to it" in told and "SIT" not in told and last() == end, told)
    box("Low", [0.5, 0.5, 0.45], [2, -7, 0.225])
    told = refused("act", name="Man", motion="WALK", to=[2, -7, 0])
    check("to a seat it is told how to sit", 'motion SIT and on "Low"' in told and last() == end, told)
    bpy.data.objects.remove(bpy.data.objects["Low"])
    for i in range(4):
        box("Step {:d}".format(i), [1.4, 0.3, 0.17 * (i + 1)], [3, -8 - 0.3 * i, 0.085 * (i + 1)])
    box("Landing", [1.4, 2, 0.68], [3, -9.95 - 0.1, 0.34])
    act(motion="WALK", path=[[3, -7.2, 0]], to=[3, -10, 0.68])
    end = skin(last())
    check("it climbs stairs", abs(end[:, 2].min() - 0.68) < 0.03 and abs(end[:, 1].mean() + 10) < 0.25, (end[:, 2].min(), end[:, 1].mean()))
    text = act(motion="WALK", to=[3, -9.4, 0.68])
    check("and says so if nothing went wrong", "WARNING" not in text, text[:300])


def other_movements():
    act(motion="WAVE", side="RIGHT", times=3, seconds=2)
    frames = range(last() - 48, last())
    hands = [joint("hand.R", f, tail=True) for f in frames]
    check("a waving hand is above the shoulder", max(h.z for h in hands) > joint("upper arm.R", frames[24]).z + 0.1)
    aside = np.array([h.x for h in hands])
    turns = int((np.diff(np.sign(np.diff(aside)[np.abs(np.diff(aside)) > 2e-3])) != 0).sum())
    check("and goes to and fro", turns >= 5, turns)
    first = last()
    act(motion="JUMP", height=0.4)
    rise = max(joint("hips", f).z for f in range(first, last())) - joint("hips", first).z
    check("a jump is as high as was asked for", abs(rise - 0.4) < 0.05, rise)
    check("and the feet come up as well", max(skin(f)[:, 2].min() for f in range(first, last(), 3)) - 0.68 > 0.35)
    act(motion="POINT", at=[6, -14, 2], side="LEFT")
    best = 180.0
    for frame in range(last() - 60, last(), 3):
        shoulder, finger = joint("upper arm.L", frame), joint("fingers.L", frame, tail=True)
        best = min(best, math.degrees((finger - shoulder).angle(Vector((6, -14, 2)) - shoulder)))
    check("it points at the place", best < 1, best)
    spot = joint("chest", last()) + Vector((0.35, -0.4, 0.1))
    side = 'LEFT' if (joint("upper arm.L", last()) - spot).length < (joint("upper arm.R", last()) - spot).length else 'RIGHT'
    act(motion="REACH", at=list(spot), side=side)
    fingers = "fingers." + side[0]
    away = (joint(fingers, last()).lerp(joint(fingers, last(), tail=True), 0.6) - spot).length
    check("a hand gets to the place it reaches for", away < 0.01, away)
    text = refused("act", name="Man", motion="SIT")
    check("sitting needs something to sit on", text and "on" in text, text)
    text = refused("travel", name="Man", path=[[0, 0, 0]])
    check("a person does not roll along like a car", text and "act" in text, text)


def sitting():
    run("act", name="Man", motion="WALK", path=[[3, -7, 0]], to=[6, -6, 0])
    box("Seat", [0.45, 0.45, 0.05], [8, -6, 0.425])
    act(motion="SIT", on="Seat")
    points = skin(last())
    over = points[(np.abs(points[:, 0] - 8) < 0.2) & (np.abs(points[:, 1] + 6) < 0.2) & (points[:, 2] > 0.38)]
    check("it sits on the seat, neither above nor in it", len(over) and abs(over[:, 2].min() - 0.45) < 0.03, over[:, 2].min() if len(over) else "nobody there")
    knee = math.degrees((joint("thigh.L", last()) - joint("shin.L", last())).angle(joint("foot.L", last()) - joint("shin.L", last())))
    check("with bent knees", 60 < knee < 125, knee)
    act(motion="STAND")
    check("and stands up again", joint("head", last()).z > 1.5, joint("head", last()).z)


def by_hand():
    first = last() + 1
    text = act(poses=[{"frame": first + 24, "joints": [{"joint": "LEFT_SHOULDER", "side": 80}]},
                      {"frame": first + 48, "joints": []}])
    arm = joint("hand.L", first + 24) - joint("upper arm.L", first + 24)
    check("any other pose can be given by its joints", abs(arm.normalized().z) < 0.45, (arm, text[:200]))
    text, picture = run("look", focus="Man", moments=6, frame=first, last_frame=last(), view="FRONT", style="SOLID")
    check("one picture shows several moments", picture and "6 moments" in text, text[:200])
    man = bpy.data.objects["Man"]
    was = joint("hips", 1)
    run("update_object", name="Man", location=[1, 0, 0])
    check("moving the figure moves its skeleton with it", abs(joint("hips", 1).x - was.x - 1) < 0.05, joint("hips", 1).x - was.x)
    check("and its movement is that of its skeleton", motion.pose_frames(man)[-1] == last())


for part in (skeleton_fits, walking, around_things, other_movements, sitting, by_hand):
    common.section(part)
common.finish()
