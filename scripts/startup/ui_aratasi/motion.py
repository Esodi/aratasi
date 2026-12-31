# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Saved poses (keyframes) and the three ways of moving between them."""

import math

import bpy
import numpy
from bpy_extras import anim_utils
from mathutils import Vector

from . import copies, desk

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


def _led_by(obj):
    """What holds the movement of ``obj``: the skeleton of a figure, or itself."""
    parent = obj.parent
    return parent if parent is not None and "aratasi_skeleton" in parent and "aratasi_landmarks" in obj else obj


def told(frames):
    """Frames in words: those of a figure that walks are hundreds."""
    return "at frames {!s}".format(list(frames)) if len(frames) <= 12 else "from frame {:d} to {:d}".format(frames[0], frames[-1])


def pose_frames(obj):
    """The frames at which a pose is saved."""
    obj = _led_by(obj)
    # Whether it is seen is no movement.
    return sorted({round(point.co.x) for curve in fcurves(obj) if not curve.data_path.startswith("hide_") for point in curve.keyframe_points})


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


_EXACT = 20_000  # Points of a turned shape that are looked at one by one.


def _bounds(obj):
    if copies.TAG in obj:
        reach = copies.reach(obj)
        if reach is not None:
            return reach
    turn = obj.matrix_world.to_3x3()
    if obj.type == 'MESH' and any(sum(abs(v) > 1e-6 * max(map(abs, row)) for v in row) > 1 for row in turn) and obj.mode == 'OBJECT' and \
            0 < len(obj.data.vertices) <= _EXACT and not obj.modifiers and obj.data.shape_keys is None:
        # The box of a thing that is turned, turned with it, is larger than the thing: a ball would grow by turning.
        points = numpy.empty(len(obj.data.vertices) * 3, numpy.float32)
        obj.data.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3) @ numpy.array(turn, numpy.float64).T
        return Vector(points.min(axis=0)) + obj.matrix_world.translation, Vector(points.max(axis=0)) + obj.matrix_world.translation
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    return Vector([min(c[i] for c in corners) for i in range(3)]), Vector([max(c[i] for c in corners) for i in range(3)])


def _family(obj):
    """``obj`` and every shape that goes along with it."""
    return [obj] + [child for child in obj.children_recursive if child.type in {'MESH', 'FONT', 'CURVE', 'SURFACE', 'META'}]


def _whole(obj):
    """The box around a thing with all that goes along with it."""
    boxes = [_bounds(one) for one in _family(obj)]
    return (Vector([min(low[i] for low, _high in boxes) for i in range(3)]),
            Vector([max(high[i] for _low, high in boxes) for i in range(3)]))


def placed():
    """Where everything is and what it is tied to, to see later whether tying moved something."""
    bpy.context.view_layer.update()
    return {obj.name: (obj.parent.name if obj.parent else "", obj.matrix_world.copy()) for obj in bpy.context.scene.objects}


def _differs(one, other):
    size = max(sum(abs(v) for v in row[:3]) for row in one) + one.translation.length
    return any(abs(a - b) > 0.01 * size + min(1e-4, 0.01 * size) for r1, r2 in zip(one, other) for a, b in zip(r1, r2))


def is_astray(name):
    """Whether it still is not where it was beside what it was tied to."""
    obj = bpy.context.scene.objects.get(name)
    if name not in desk.now().strays or obj is None or obj.parent is None or obj.parent.name != desk.now().strays[name][0]:
        return False
    return _differs(obj.parent.matrix_world @ desk.now().strays[name][1], obj.matrix_world)


def astray(before):
    """Find what jumped by being tied to something since ``before``, and remember where it was. Returns the names."""
    found = []
    for name, (parent, matrix) in placed().items():
        if name not in before or not parent or parent == before[name][0] or parent not in before or not _differs(before[name][1], matrix):
            continue
        desk.now().strays[name] = parent, before[parent][1].inverted_safe() @ before[name][1]
        if is_astray(name):
            found.append(name)
        else:
            del desk.now().strays[name]  # Both were moved, together.
    return found


def tie(obj, others):
    """Let ``others`` go along with ``obj`` from now on, without moving any. What had jumped before is put back."""
    scene = bpy.context.scene
    frames = pose_frames(obj)
    if frames:  # Where it stands when it is itself: something that grows is full size only at the end.
        scene.frame_set(frames[-1] if any(curve.data_path == "scale" for curve in fcurves(obj)) else frames[0])
    bpy.context.view_layer.update()
    places = {other: (obj.matrix_world @ desk.now().strays[other.name][1] if is_astray(other.name) and other.parent == obj
                      else other.matrix_world.copy()) for other in others}
    for other, place in places.items():
        other.parent = obj
        other.parent_type = 'OBJECT'
        other.matrix_parent_inverse = obj.matrix_world.inverted_safe()
        other.matrix_basis = place
        desk.now().strays.pop(other.name, None)
    bpy.context.view_layer.update()


def left_behind(obj):
    """Smaller things that touch ``obj`` and would stay where they are when it moves, such as the legs of a seat."""
    family = _family(obj)
    low, high = _whole(obj)
    near = min(0.002, 0.05 * max(high - low)) + 0.01 * max(high - low)
    room = (high.x - low.x) * (high.y - low.y) * (high.z - low.z)
    found = []
    for other in bpy.context.scene.objects:
        if other in family or other.type != 'MESH' or other.parent or pose_frames(other) or not other.visible_get():
            continue
        a, b = _bounds(other)
        if all(a[i] <= high[i] + near and low[i] <= b[i] + near for i in range(3)) and \
                (b.x - a.x) * (b.y - a.y) * (b.z - a.z) < room:
            found.append(other)
    return found


def _lowest(obj):
    """The real lowest point: the box around a ball that turned reaches further down than the ball."""
    if obj.type == 'MESH' and obj.mode == 'OBJECT' and 0 < len(obj.data.vertices) <= 20000 and not obj.modifiers:
        row = obj.matrix_world[2]
        return min(row[0] * v.co.x + row[1] * v.co.y + row[2] * v.co.z + row[3] for v in obj.data.vertices)
    return _bounds(obj)[0].z


def _under(obj, low, high):
    """How high the surface is that ``obj`` stands on or would fall on."""
    reach = max((high - low).length, 1e-6)
    family = _family(obj)
    origin = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z + reach * 1e-3))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for _ in range(8):  # Past the thing itself and what belongs to it.
        hit, at, _normal, _index, found, _matrix = bpy.context.scene.ray_cast(depsgraph, origin, (0.0, 0.0, -1.0))
        if not hit:
            break
        if found.original not in family:
            return at.z
        origin.z = at.z - reach * 1e-3
    return min(low.z, 0.0)


def ground(obj, x, y):
    """How high the land is at a place, whatever stands on it, or 0 where there is none."""
    for land in bpy.context.scene.objects:
        if land != obj and land.type == 'MESH' and land.get("aratasi_around") == "LAND":
            into, top = land.matrix_world.inverted(), _bounds(land)[1].z + 1.0
            hit, at, _normal, _index = land.ray_cast(into @ Vector((x, y, top)), into.to_3x3() @ Vector((0.0, 0.0, -1.0)))
            if hit:
                return (land.matrix_world @ at).z
    return 0.0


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
    low, high = _whole(obj)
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
    rig = _led_by(obj)
    if "aratasi_skeleton" in rig and any(curve.data_path.startswith("pose.") for curve in fcurves(rig)):
        from .assistant import acting
        frames = pose_frames(rig)
        faults = acting.check(rig, (frames[0], frames[-1])) if len(frames) > 1 else ()
        return "WARNING: {:s}.".format("; ".join(faults)) if faults else ""
    from .assistant import filming
    seen = []
    family = _family(obj)
    with filming.only(family):
        for frame in pose_frames(obj)[:24]:
            bpy.context.scene.frame_set(frame)
            low, high = _whole(obj)
            low.z = min(_lowest(one) for one in family)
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
