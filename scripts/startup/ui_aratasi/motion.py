# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Saved poses (keyframes) and the three ways of moving between them."""

import math

import bpy
from bpy_extras import anim_utils
from mathutils import Vector

STYLES = (
    ('STEADY', "Steady", "The same speed all the way"),
    ('SMOOTH', "Smooth", "Start and stop gently"),
    ('BOUNCY', "Bouncy", "Arrive with a bounce"),
)

_INTERPOLATION = {'STEADY': ('LINEAR', 'AUTO'), 'SMOOTH': ('BEZIER', 'AUTO'), 'BOUNCY': ('BOUNCE', 'EASE_OUT')}


def fcurves(obj):
    animation = obj.animation_data
    if animation is None or animation.action is None or animation.action_slot is None:
        return []
    bag = anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)
    return [] if bag is None else list(bag.fcurves)


def pose_frames(obj):
    """The frames at which a pose is saved."""
    return sorted({round(point.co.x) for curve in fcurves(obj) for point in curve.keyframe_points})


def save_pose(obj, frame):
    paths = ["location", "scale"]
    paths.append({
        'QUATERNION': "rotation_quaternion",
        'AXIS_ANGLE': "rotation_axis_angle",
    }.get(obj.rotation_mode, "rotation_euler"))
    for path in paths:
        obj.keyframe_insert(path, frame=frame)


def set_style(obj, style):
    interpolation, easing = _INTERPOLATION[style]
    for curve in fcurves(obj):
        for point in curve.keyframe_points:
            point.interpolation = interpolation
            point.easing = easing
        curve.update()


# -----------------------------------------------------------------------------
# Ready-made movements, sized to the thing that moves

READY_MADE = ('BOUNCE', 'HOP', 'SPIN', 'SWING', 'FLOAT', 'SHAKE', 'GROW')


def _bounds(obj):
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    return Vector([min(c[i] for c in corners) for i in range(3)]), Vector([max(c[i] for c in corners) for i in range(3)])


def _lowest(obj):
    """The real lowest point: the box around a ball that turned reaches further down than the ball."""
    if obj.type == 'MESH' and obj.mode == 'OBJECT' and 0 < len(obj.data.vertices) <= 20000 and not obj.modifiers:
        row = obj.matrix_world[2]
        return min(row[0] * v.co.x + row[1] * v.co.y + row[2] * v.co.z + row[3] for v in obj.data.vertices)
    return _bounds(obj)[0].z


def _under(obj, low, high):
    """How high the surface is that ``obj`` stands on or would fall on."""
    reach = max((high - low).length, 1e-3)
    origin = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z + reach * 1e-3))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for _ in range(8):  # Past the thing itself and what belongs to it.
        hit, at, _normal, _index, found, _matrix = bpy.context.scene.ray_cast(depsgraph, origin, (0.0, 0.0, -1.0))
        if not hit:
            break
        if found.original != obj and found.original.parent != obj:
            return at.z
        origin.z = at.z - reach * 1e-3
    return min(low.z, 0.0)


def _write(obj, path, index, keys):
    """Replace one movement by ``keys``: frame, value, and how it goes on from there."""
    animation = obj.animation_data
    if animation is not None and animation.action is not None and animation.action_slot is not None:
        bag = anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)
        for curve in list(bag.fcurves) if bag is not None else ():
            if curve.data_path == path and curve.array_index == index:
                bag.fcurves.remove(curve)
    values = getattr(obj, path)
    for frame, value, _interpolation, _easing in keys:
        values[index] = value
        obj.keyframe_insert(path, index=index, frame=frame)
    for curve in fcurves(obj):
        if curve.data_path == path and curve.array_index == index:
            for point, (_frame, _value, interpolation, easing) in zip(curve.keyframe_points, keys):
                point.interpolation, point.easing = interpolation, easing
            curve.update()


def ready_made(obj, kind, *, times=None, seconds=None, height=None, start=1):
    """Animate ``obj`` with one of :data:`READY_MADE`. Returns the last frame and what it does, in words."""
    scene = bpy.context.scene
    scene.frame_set(start)
    bpy.context.view_layer.update()
    rate = scene.render.fps / scene.render.fps_base
    low, high = _bounds(obj)
    size = max(high - low) or 1.0
    times = max(int(times or (2 if kind in {'BOUNCE', 'HOP', 'SWING', 'FLOAT'} else 6 if kind == 'SHAKE' else 1)), 1)

    def frames(moments, natural):
        """Frames for ``moments`` in seconds, stretched to the wished length and never two on one frame."""
        factor = seconds / natural if seconds else 1.0
        found = []
        for moment in moments:
            frame = start + round(moment * factor * rate)
            found.append(max(frame, found[-1] + 2) if found else frame)
        return found

    if kind in {'BOUNCE', 'HOP'}:
        ground = _under(obj, low, high)
        drop = low.z - ground
        falls = kind == 'BOUNCE' and drop > size * 0.05
        first = height or (drop if falls else (high.z - low.z or size) * 1.5)
        peaks = [first * (0.55 ** (i + 1 if falls else i) if kind == 'BOUNCE' else 1.0) for i in range(times)]
        halves = ([drop] if falls else []) + [peak for peak in peaks for _ in (0, 1)]
        lengths = [math.sqrt(2 * half / 9.81) for half in halves]  # As long as a real fall takes.
        slower = max((0.45 * times + 0.3) / sum(lengths), 1.0)  # Small things would be too quick to see.
        moments = [sum(lengths[:i]) * slower for i in range(len(lengths) + 1)]
        at = obj.location.z
        rest = at - drop if falls or kind == 'BOUNCE' else at
        levels = ([at] if falls else []) + [rest] + [z for peak in peaks for z in (rest + peak, rest)]
        rising = [after > before for before, after in zip(levels, levels[1:])] + [False]
        when = frames(moments, moments[-1])
        _write(obj, "location", 2, [
            (frame, z, 'QUAD', 'EASE_OUT' if up else 'EASE_IN') for frame, z, up in zip(when, levels, rising)])
        words = "{:s}{:s} {:d} time{:s}, {:.2g} m high at first".format(
            "falls {:.2g} m and ".format(drop) if falls else "", "bounces" if kind == 'BOUNCE' else "hops", times,
            "" if times == 1 else "s", peaks[0])
    elif kind in {'SPIN', 'SWING'}:
        if obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'}:
            obj.rotation_mode = 'XYZ'
        axis = 2 if kind == 'SPIN' else 1
        base = obj.rotation_euler[axis]
        if kind == 'SPIN':
            when = frames([0.0, 2.0 * times], 2.0 * times)
            _write(obj, "rotation_euler", axis, [
                (when[0], base, 'LINEAR', 'AUTO'), (when[1], base + math.tau * times, 'LINEAR', 'AUTO')])
            words = "turns around {:d} time{:s}".format(times, "" if times == 1 else "s")
        else:
            turns = [0.0] + [a for _ in range(times) for a in (1.0, -1.0)] + [0.0]
            when = frames([i * 0.7 for i in range(len(turns))], (len(turns) - 1) * 0.7)
            _write(obj, "rotation_euler", axis, [
                (frame, base + math.radians(25) * turn, 'SINE', 'EASE_IN_OUT') for frame, turn in zip(when, turns)])
            words = "swings {:d} time{:s}, 25 degrees to each side".format(times, "" if times == 1 else "s")
    elif kind == 'GROW':
        when = frames([0.0, 1.0], 1.0)
        for axis, value in enumerate(tuple(obj.scale)):
            _write(obj, "scale", axis, [(when[0], value * 0.01, 'BACK', 'EASE_OUT'), (when[1], value, 'BACK', 'EASE_OUT')])
        words = "grows from nothing to its full size"
    else:
        axis, far = (2, height or size * 0.3) if kind == 'FLOAT' else (0, height or size * 0.1)
        base = obj.location[axis]
        offsets = [0.0] + [o for _ in range(times) for o in ((far, 0.0) if kind == 'FLOAT' else (far, -far))]
        offsets += [] if kind == 'FLOAT' else [0.0]
        step = 1.0 if kind == 'FLOAT' else 0.09
        when = frames([i * step for i in range(len(offsets))], (len(offsets) - 1) * step)
        _write(obj, "location", axis, [(frame, base + o, 'SINE', 'EASE_IN_OUT') for frame, o in zip(when, offsets)])
        words = "{:s} {:d} time{:s}, by {:.2g} m".format(
            "floats up and down" if kind == 'FLOAT' else "shakes", times, "" if times == 1 else "s", far)
    return when[-1], words


def what_shows(obj):
    """What is wrong with the way ``obj`` moves, for whoever cannot see it. Empty if nothing is."""
    scene = bpy.context.scene
    seen = []
    for frame in pose_frames(obj)[:24]:
        scene.frame_set(frame)
        low, high = _bounds(obj)
        low.z = _lowest(obj)
        seen.append((frame, obj.matrix_world.translation.copy(), obj.matrix_world.to_euler(), low, high))
    if len(seen) < 2:
        return "WARNING: it has fewer than two poses, so it stands still."
    size = max(max(high - low) for _frame, _at, _turn, low, high in seen) or 1.0
    travel = max((at - seen[0][1]).length for _frame, at, _turn, _low, _high in seen)
    turns = any(abs(a - b) > 0.03 for item in seen for a, b in zip(item[2], seen[0][2])) or any(
        abs(a - b) > 0.05 for curve in fcurves(obj) if curve.data_path.startswith("rotation")
        for a, b in [(min(p.co.y for p in curve.keyframe_points), max(p.co.y for p in curve.keyframe_points))])
    grows = any(((high - low) - (seen[0][4] - seen[0][3])).length > size * 0.03 for _f, _a, _t, low, high in seen)
    said = ""
    if travel < size * 0.15 and not turns and not grows:
        said = ("WARNING: it moves only {:.3g} m, while it is {:.3g} m big, so nobody will see it. Call animate again with "
                "distances of at least {:.3g} m, or use motion. ").format(travel, size, size)
    deep = min(seen, key=lambda item: item[3].z)
    if deep[3].z < -0.05 * size and obj.type in {'MESH', 'FONT', 'CURVE', 'SURFACE', 'META'}:
        said += "WARNING: at frame {:d} it is {:.3g} m under the floor; z of its centre should be at least {:.3g} there.".format(
            deep[0], -deep[3].z, deep[1].z - deep[3].z)
    return said.strip()
