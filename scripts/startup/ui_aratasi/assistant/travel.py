# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Things that go somewhere: a car along a road, a plane through the air, a boat, a train on a loop.

The way is a smooth line through the points that were given. The thing goes along it at an even
pace, looks where it goes, follows the ground, leans in bends, and its wheels turn exactly as far
as they roll.
"""

import math

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from .. import motion, stages
from .base import ToolError, find, one_line, out_of_sight, rounded, vector

FRONTS = {"-Y": Vector((0, -1, 0)), "+Y": Vector((0, 1, 0)), "+X": Vector((1, 0, 0)), "-X": Vector((-1, 0, 0))}


def smooth_line(points, loop=False, dense=60):
    """A line without corners through ``points`` in space."""
    points = [np.array(p, float) for p in points]
    kept = [points[0]]
    for p in points[1:]:
        if np.linalg.norm(p - kept[-1]) > 1e-6:
            kept.append(p)
    if loop and len(kept) > 2 and np.linalg.norm(kept[0] - kept[-1]) < 1e-6:
        kept.pop()
    if len(kept) < 2:
        raise ToolError("a way needs two different points at least")
    if len(kept) == 2:
        return np.linspace(kept[0], kept[1], 400) if not loop else np.concatenate([np.linspace(kept[0], kept[1], 200), np.linspace(kept[1], kept[0], 200)])
    if loop:
        ends = [kept[-1], *kept, kept[0], kept[1]]
    else:
        ends = [2 * kept[0] - kept[1], *kept, 2 * kept[-1] - kept[-2]]
    line = []
    for p0, p1, p2, p3 in zip(ends, ends[1:], ends[2:], ends[3:]):
        t0 = 0.0
        t1 = t0 + max(np.linalg.norm(p1 - p0), 1e-9) ** 0.5
        t2 = t1 + max(np.linalg.norm(p2 - p1), 1e-9) ** 0.5
        t3 = t2 + max(np.linalg.norm(p3 - p2), 1e-9) ** 0.5
        t = np.linspace(t1, t2, dense, endpoint=False)[:, None]
        a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
        a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
        a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
        b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
        b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
        line.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    return np.concatenate([*line, (kept[0] if loop else kept[-1])[None]])


def lengths(line):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])


def along(line, far, s):
    return np.stack([np.interp(s, far, line[:, i]) for i in range(line.shape[1])], axis=-1)


def progress(p, style):
    """How much of the way is done after the share ``p`` of the time."""
    if style == 'STEADY':
        return p
    ramp = 0.18  # Speeding up at the start and slowing down at the end, even in between.
    top = 1 / (1 - ramp)
    return np.where(p < ramp, top * p * p / (2 * ramp), np.where(p > 1 - ramp, 1 - top * (1 - p) ** 2 / (2 * ramp), top * (p - ramp / 2)))


def save(obj, path, frames, table, allowed):
    """Save as many of the frames as are needed to stay within ``allowed`` of all of them."""
    from . import acting
    keep = acting._needed(np.asarray(frames, float), np.asarray(table, float), allowed)
    for i in range(np.shape(table)[1]):
        motion._write(obj, path, i, [(int(frames[k]), float(table[k][i]), 'LINEAR', 'AUTO') for k in keep])
    return len(keep)


def _surface(depsgraph, x, y, z, up):
    """The height of what is below a place, or None."""
    hit, at, _normal, _i, _found, _m = bpy.context.scene.ray_cast(depsgraph, Vector((x, y, z + up)), (0, 0, -1))
    return at.z if hit else None


_ORDERS = {0: ('XYZ', 0), 1: ('YXZ', 1), 2: ('ZYX', 2)}  # So that the turn about that axis comes first, inside all others.


def _wheel(wheel):
    """Which of its own directions is the axle of a wheel, and its radius."""
    sizes = list(wheel.dimensions)
    axle = min(range(3), key=lambda i: sizes[i])
    others = [sizes[i] for i in range(3) if i != axle]
    if min(others) < 0.9 * max(others) or sizes[axle] > 0.95 * max(others):
        raise ToolError("{:s} is not round like a wheel: {!s}".format(one_line(wheel.name), rounded(sizes)))
    radius = max(others) / 2
    if wheel.type == 'MESH' and len(wheel.data.vertices):
        points = np.empty(len(wheel.data.vertices) * 3, np.float32)
        wheel.data.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3) * np.array(wheel.matrix_world.to_scale())
        points -= (points.max(axis=0) + points.min(axis=0)) / 2
        if np.linalg.norm(np.delete(points, axle, axis=1), axis=1).max() > 1.15 * radius:
            raise ToolError("{:s} is not round like a wheel: it has corners".format(one_line(wheel.name)))
    return axle, radius


def roll(wheel, frames, way, ahead_at):
    """
    Turn a wheel about its own axle as far as it rolls. ``way`` is how far it has gone at each frame, ``ahead_at`` where
    the whole thing looks at the start. Returns its radius.
    """
    axle, radius = _wheel(wheel)
    world = wheel.matrix_world.to_3x3().normalized()
    direction = world.col[axle].normalized()
    forward_turn = Vector((0, 0, 1)).cross(ahead_at)
    if abs(direction.dot(forward_turn)) < 0.5:
        raise ToolError("the axle of {:s} does not lie across the way it goes. Turn it, or say with front which side of the thing is its front".format(
            one_line(wheel.name)))
    sign = 1.0 if direction.dot(forward_turn) > 0 else -1.0
    order, index = _ORDERS[axle]
    own = wheel.matrix_basis.to_quaternion() if wheel.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'} else wheel.rotation_euler.to_quaternion()
    if wheel.animation_data is not None:
        for curve in list(motion.fcurves(wheel)):
            if curve.data_path.startswith("rotation"):
                motion._write(wheel, curve.data_path, curve.array_index, [])
    wheel.rotation_mode = order
    wheel.rotation_euler = own.to_euler(order)
    first = wheel.rotation_euler[index]
    table = [(first + sign * s / radius,) for s in way]
    from . import acting
    keep = acting._needed(np.asarray(frames, float), np.array(table), 0.002)
    motion._write(wheel, "rotation_euler", index, [(int(frames[k]), table[k][0], 'LINEAR', 'AUTO') for k in keep])
    return radius


def _nose(obj, low, high, way, front):
    """The direction of the side that goes ahead, level, as the thing stands now, and what that side is called."""
    if front is not None:
        return FRONTS[front].copy(), front
    turn = obj.matrix_world.to_3x3().normalized()
    level = [(obj.dimensions[i], turn.col[i]) for i in range(3) if abs(turn.col[i].z) < 0.3]
    level.sort(key=lambda item: -item[0])
    if len(level) == 2 and level[0][0] > 1.15 * level[1][0]:
        # Longer than wide: the front is at one of the short ends. Which one, the way tells: the one that turns less.
        side = Vector((level[0][1].x, level[0][1].y, 0)).normalized()
        nose = side if side.dot(way) >= -1e-6 else -side
    else:
        nose = Vector((turn.col[1].x, turn.col[1].y, 0)) * -1
        nose = nose.normalized() if nose.length > 0.3 else FRONTS["-Y"].copy()
    return nose, max(FRONTS, key=lambda key: FRONTS[key].dot(nose))


def travel(args):
    """The tool ``travel``."""
    obj = find(args["name"])
    for name in args.get("wheels") or ():
        _wheel(find(name))  # Before anything is changed.
    family = [obj, *obj.children_recursive, *(find(name) for key in ("wheels", "together") for name in args.get(key) or ())]
    with out_of_sight(family) as depsgraph:
        return _travel(obj, args, depsgraph)


def _travel(obj, args, depsgraph):
    if obj.type == 'ARMATURE' and "aratasi_skeleton" in obj or "aratasi_landmarks" in obj:
        raise ToolError("a person walks by itself: use act with motion WALK or RUN and path")
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    first = int(args.get("first_frame", 1))
    scene.frame_set(first)
    bpy.context.view_layer.update()
    wheels = [find(name) for name in args.get("wheels") or ()]
    others = [find(name) for name in args.get("together") or ()]
    others = [other for other in dict.fromkeys(others + wheels) if other != obj]
    if any(obj == child or obj in child.children_recursive for child in others):
        raise ToolError("{:s} is tied to one of those already; name that one instead".format(one_line(obj.name)))
    if others:
        motion.tie(obj, others)
        scene.frame_set(first)
    if obj.parent is not None:
        raise ToolError("{:s} is tied to {:s} and goes along with it; let that one travel".format(one_line(obj.name), one_line(obj.parent.name)))
    loop = bool(args.get("loop"))
    points = [vector(p, "path") for p in args["path"]]
    low, high = motion._whole(obj)
    size = high - low
    here = obj.matrix_world.translation.copy()
    begins = (points[0] - here).length < 0.02 * max(size) or loop and len(points) > 2
    if not begins:
        points.insert(0, here)
    ground = args.get("ground")
    family = {obj, *obj.children_recursive}
    lift = here.z - low.z  # From the bottom to where its place is counted from.
    below = _surface(depsgraph, here.x, here.y, low.z, 0.05 * size.z + 0.02)
    on_ground = ground if ground is not None else (
        abs(low.z - (below or 0.0)) < 0.05 * max(size.z, 0.01) and all(abs(p.z - here.z) < 0.6 * size.z or abs(p.z) < 1e-6 for p in points))
    line = smooth_line([p[:] for p in points], loop)
    if on_ground:
        line[:, 2] = 0
    far = lengths(line)
    whole = float(far[-1])
    if whole < 1e-6:
        raise ToolError("the way has no length")
    rate = scene.render.fps / scene.render.fps_base
    natural = max(whole / max(2.2 * max(size), 1e-6), 1.5) if whole < 60 * max(size) else 25.0
    seconds = args.get("seconds") or natural
    if not 0.1 <= seconds <= 3600:
        raise ToolError("seconds has to be from 0.1 to 3600")
    frames = np.arange(first, first + max(round(seconds * rate), 2) + 1)
    style = args.get("style", 'STEADY' if loop else 'SMOOTH')
    s = progress(np.linspace(0, 1, len(frames)), style) * whole
    places = along(line, far, s)
    # Where it looks: along the line, a little before and behind, so that it turns smoothly.
    reach = max(min(0.35 * max(size.x, size.y), whole / 8), whole * 1e-4)

    def at(x):
        return along(line, far, np.mod(x, whole) if loop else np.clip(x, 0, whole))
    ways = at(s + reach) - at(s - reach)
    nose, front = _nose(obj, low, high, Vector((ways[0][0], ways[0][1], 0)).normalized(), args.get("front"))
    keep_turn = args.get("turn") == 'KEEP'
    base = obj.matrix_world.to_3x3().normalized()
    # How it stands now, without the way it looks: a shape may lie on its side in its own directions.
    stand = Matrix.Rotation(-math.atan2(nose.x, -nose.y), 3, 'Z') @ base
    lean = math.radians(max(-60.0, min(60.0, args.get("lean", 0.0))))
    turns, rows, before, tops = [], [], None, []
    headings = np.unwrap(np.arctan2(ways[:, 0], -ways[:, 1]))
    curve = np.gradient(headings, s + np.linspace(0, 1e-6 * whole, len(s)))  # How much it turns for each metre.
    if loop:
        curve[0] = curve[-1] = (curve[1] + curve[-2]) / 2
    # One sharp spot, such as a corner between two points, does not decide how far it leans everywhere else.
    sharpest = float(np.percentile(np.abs(curve), 90)) or 1.0
    round_ = max(int(0.15 * rate), 1)
    lying = np.clip(curve / sharpest, -1, 1)
    lying = np.convolve(np.concatenate([lying[-round_ - 1:-1], lying, lying[1:round_ + 1]]) if loop else np.pad(lying, round_, mode='edge'),
                        np.ones(2 * round_ + 1) / (2 * round_ + 1), 'valid')
    gaps = 0
    wide_, long_ = (size.x, size.y)
    span = 0.32 * max(wide_, long_)
    for i, place in enumerate(places):
        x, y, z = place
        heading = headings[i]
        ahead = Vector((math.sin(heading), -math.cos(heading), 0))
        up = Vector((0, 0, 1))
        if on_ground:
            left = Vector((math.cos(heading), math.sin(heading), 0))
            search = (tops[-1] if tops else (below or 0.0))
            found = [_surface(depsgraph, *(Vector((x, y, 0)) + ahead * a + left * b)[:2], search, 0.6 * size.z + span)
                     for a, b in ((span, 0), (-span, 0), (0, 0.3 * min(wide_, long_)), (0, -0.3 * min(wide_, long_)), (0, 0))]
            gaps += sum(f is None for f in found) > 2
            heights = [f if f is not None else 0.0 for f in found]
            slope = Vector((*(ahead * 2 * span)[:2], heights[0] - heights[1]))
            across = Vector((*(left * 0.6 * min(wide_, long_))[:2], heights[2] - heights[3]))
            up = slope.normalized().cross(across.normalized()) * -1
            if up.z < 0:
                up = -up
            up.normalize()
            level = max((heights[0] + heights[1]) / 2, (heights[2] + heights[3]) / 2, heights[4])
            tops.append(level)
            ground_at = Vector((x, y, level))
            place = ground_at + up * lift
        elif not keep_turn:
            rise = math.atan2(ways[i][2], math.hypot(ways[i][0], ways[i][1]))
            up = Matrix.Rotation(-rise, 3, Vector((math.cos(heading), math.sin(heading), 0))) @ up
        rows.append(tuple(float(v) for v in place))
        if keep_turn:
            continue
        nose_way = (ahead - up * ahead.dot(up)).normalized()
        side = up.cross(nose_way)  # To its left, as the X of a thing is that looks along -Y.
        matrix = Matrix((side, nose_way * -1, up)).transposed()
        if lean:
            matrix = matrix @ Matrix.Rotation(lean * float(lying[i]), 3, 'Y')
        euler = (matrix @ stand).to_euler('XYZ', before) if before is not None else (matrix @ stand).to_euler('XYZ')
        before = euler
        turns.append(euler[:])
    obj.rotation_mode = 'XYZ'
    if not keep_turn:
        obj.rotation_euler = Euler(turns[0], 'XYZ')
    allowed = 2e-4 * max(size)
    for i in range(3):  # A size that was animated before stays; the way and the turn are new.
        motion._write(obj, "location", i, [])
        if not keep_turn:
            motion._write(obj, "rotation_euler", i, [])
    saved = save(obj, "location", frames, rows, allowed)
    if not keep_turn:
        save(obj, "rotation_euler", frames, turns, 4e-4)
    scene.frame_set(first)
    bpy.context.view_layer.update()
    said = []
    ahead = Vector((math.sin(headings[0]), -math.cos(headings[0]), 0))
    # The wheels roll on the way the thing really goes, over hills too.
    gone = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(np.array(rows), axis=0), axis=1))])
    for wheel in wheels:
        radius = roll(wheel, frames, gone, ahead)
        said.append("{:s} turns {:.4g} times".format(one_line(wheel.name), gone[-1] / (math.tau * radius)))
    others_move = any(o != obj and o not in family and o.animation_data and o.animation_data.action for o in scene.objects)
    last = int(frames[-1])
    scene.frame_start = min(scene.frame_start, first) if others_move else first
    scene.frame_end = max(last, scene.frame_end) if others_move else last
    scene.frame_set(scene.frame_start)
    behind = [other for other in motion.left_behind(obj) if other not in others]
    speed = gone[-1] / seconds
    text = "{:s} travels {:.4g} m in {:.4g} s, from frame {:d} to {:d}, from {!s} to {!s}, {:.3g} m a second ({:.3g} km an hour){:s}, its {:s} side ahead; {:d} poses.".format(
        one_line(obj.name), gone[-1], seconds, first, last, rounded(rows[0]), rounded(rows[-1]), speed, speed * 3.6,
        ", on the ground" if on_ground else "", front, saved)
    if keep_turn:
        text = text.replace(", its {:s} side ahead".format(front), ", without turning")
    if said:
        text += " " + "; ".join(said[:12]) + "."
    if gaps:
        text += " NOTE: for {:.0f} % of the way there is no ground below it, so it goes at z 0 there.".format(100 * gaps / len(places))
    # Over a stretch as long as half of it: where it hardly moves yet, a millimetre up would count as a cliff.
    steepest, begin, stretch = 0.0, 0, 0.5 * max(size)
    for end in range(len(rows)):
        while s[end] - s[begin] >= stretch:
            steepest = max(steepest, abs(rows[end][2] - rows[begin][2]) / max(math.hypot(rows[end][0] - rows[begin][0], rows[end][1] - rows[begin][1]), 1e-9))
            begin += 1
    if on_ground and steepest > 0.7:
        text += " WARNING: the ground rises {:.0f} % in places, which nothing on wheels climbs.".format(100 * steepest)
    if behind:
        text += " NOTE: {:s} touch it and stay behind. If they belong to it, call travel again with together: {:s}".format(
            ", ".join(one_line(o.name) for o in behind[:20]), str([o.name for o in behind[:20]]).replace("'", '"'))
    return text
