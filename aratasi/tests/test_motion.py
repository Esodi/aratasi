# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Ready-made movements: they fit the thing that moves, and a movement nobody can see is noticed. No window needed."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import motion
from ui_aratasi.assistant import tools


def thing(name, size, location):
    text, _image, failed = tools.run("add_object", {
        "shape": "SPHERE", "name": name, "size": [size] * 3, "location": location})
    assert not failed, text
    return bpy.data.objects[name]


def bottoms(obj):
    scene = bpy.context.scene
    found = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        found.append(motion._bounds(obj)[0].z)
    scene.frame_set(scene.frame_start)
    return found


def landings(heights, floor, near):
    """How often it comes down to ``floor`` from above."""
    return sum(1 for before, now in zip(heights, heights[1:]) if before > floor + near >= now)


def steps():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)

    for size in (0.05, 1.0, 12.0):
        ball = thing("Ball", size, [0, 0, size / 2])
        text, _image, failed = tools.run("animate", {"name": "Ball", "motion": "BOUNCE", "times": 2})
        heights = bottoms(ball)
        check("a ball of {:g} m on the floor bounces twice".format(size), not failed and
              landings(heights, 0.0, size * 0.05) == 2 and max(heights) > size and min(heights) > -size * 0.01, text)
        check("and ends where it began", abs(heights[-1] - heights[0]) < size * 0.01)
        bpy.data.objects.remove(ball)

    ball = thing("Ball", 1.0, [-2, 0, 3])
    text, _image, failed = tools.run("animate", {"name": "Ball", "motion": "BOUNCE", "times": 2, "seconds": 2})
    heights = bottoms(ball)
    check("one in the air falls first", not failed and "falls" in text and abs(heights[0] - 2.5) < 1e-3 and
          landings(heights, 0.0, 0.05) == 3 and min(heights) > -0.01, text)
    check("in the time that was asked", abs(bpy.context.scene.frame_end - 49) <= 1, bpy.context.scene.frame_end)

    tools.run("add_object", {"shape": "CUBE", "name": "Table", "size": [2, 2, 1], "location": [5, 0, 0.5]})
    cup = thing("Cup", 0.2, [5, 0, 2.0])
    text, _image, failed = tools.run("animate", {"name": "Cup", "motion": "BOUNCE", "times": 1})
    check("it bounces on what is below it", not failed and abs(min(bottoms(cup)) - 1.0) < 0.01, text)
    check("another thing keeps its film length", bpy.context.scene.frame_end >= 49)

    for kind in motion.READY_MADE:
        obj = thing("T_" + kind, 1.0, [0, 9, 0.5])
        text, _image, failed = tools.run("animate", {"name": obj.name, "motion": kind})
        again, _image, failed_again = tools.run("animate", {"name": obj.name, "motion": kind})
        check("{:s} can be seen, also when asked twice".format(kind),
              not failed and not failed_again and (kind == 'SHAKE' or not motion.what_shows(obj)), (text, again, motion.what_shows(obj)))
        bpy.data.objects.remove(obj)

    # What a small model really sent.
    bpy.data.objects.remove(ball)
    ball = thing("Ball", 1.0, [0, 0, 0.5])
    text, _image, failed = tools.run("animate", {"name": "Ball", "poses": [
        {"frame": 1, "location": [0, 0, 0.1]}, {"frame": 12, "location": [0, 0, 0.05]}]})
    check("a movement too small to see is told", "nobody will see" in text and "under the floor" in text, text)
    text, _image, failed = tools.run("animate", {"name": "Ball", "poses": [
        {"frame": 1, "location": [0, 0, 0.5]}, {"frame": 12, "location": [3, 0, 0.5]}]})
    check("a good one is not", not failed and "WARNING" not in text, text)
    text, _image, failed = tools.run("animate", {"name": "Ball"})
    check("neither a motion nor poses is an error", failed and "BOUNCE" in text, text)
    text, _image, failed = tools.run("add_object", {
        "shape": "CYLINDER", "name": "Mug", "size": [0.1, 0.1, 0.1], "location": [5, 0.5, 1.03]})
    check("a mug that sinks into the table is told where to stand", "inside Table" in text and "z to 1.05" in text, text)
    text, _image, failed = tools.run("add_object", {
        "shape": "CYLINDER", "name": "Glass", "size": [0.1, 0.1, 0.1], "location": [5, -0.5, 1.05]})
    check("one that stands on it is not", "NOTE" not in text and "bottom z 1," in text, text)
    text, _image, failed = tools.run("add_object", {"shape": "SPHERE", "name": "Ball"})
    check("a second thing of the same name is told", "already was a Ball" in text, text)


common.section(steps)
common.finish()
