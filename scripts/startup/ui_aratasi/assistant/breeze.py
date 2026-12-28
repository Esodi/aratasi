# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Hair that swings, and wind in hair and plants.

Hair hangs. When a head tilts, stops or turns, what pulls at the hair is no longer the same as before, and it follows
like a pendulum: the longer, the slower, and it comes to rest again. That is worked out here for two pendulums, one for
the quick and one for the slow strands, and saved as movement. Every strand then lies between the two by its own share,
bends from the root on as far as hair bends, keeps its length and stays outside the head and the body.
"""

import contextlib
import math

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Vector

from ..weave import Weave
from . import acting, skeleton
from .base import ToolError, one_line

SWING = "Swing"  # The modifier on hair.
WIND = "Wind"  # The modifier on plants.
AIR = "aratasi_wind"  # On the scene: the wind that blows, in metres a second.
FREE = "hangs_free"  # On the points of hair: 0 where it lies on the head, 1 where it hangs.
NEAR_HAIR = "aratasi_near_hair"  # Points of a skin that hair is kept out of.
_G = 9.81
_BENDS = 0.045  # Metres from the root after which hair goes its own way.
_SHORT = 0.012  # Hair shorter than this stands by itself.
# How far each kind of plant gives way: degrees at a wind of one metre a second; it grows with the square of the wind.
_YIELDS = {'GRASS': 0.75, 'FLOWERS': 0.6, 'BUSH': 0.1, 'PALM': 0.09, 'BIRCH': 0.07, 'PINE': 0.035, 'OAK': 0.03, 'CACTUS': 0.0, 'ROCK': 0.0}
_MOST = 38.0  # Degrees that nothing leans beyond.


# -----------------------------------------------------------------------------
# Saved values of a modifier

def _write(obj, path, frames, table, allowed):
    """Save rows of values for a property of ``obj``, only at the frames that are needed."""
    table = np.atleast_2d(np.asarray(table, float))
    table = table.T if table.shape[0] != len(frames) else table
    chosen = acting._needed(np.asarray(frames, float), table, allowed)
    obj.keyframe_insert(path, frame=float(frames[0]))
    animation = obj.animation_data
    bag = anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)
    for i in range(table.shape[1]):
        curve = bag.fcurves.find(path, index=i)
        curve.keyframe_points.clear()
        curve.keyframe_points.add(len(chosen))
        curve.keyframe_points.foreach_set("co", [v for k in chosen for v in (float(frames[k]), float(table[k, i]))])
        for point in curve.keyframe_points:
            point.interpolation = 'LINEAR'
        curve.update()


def _bag_of(owner):
    """The saved movement of anything, or None."""
    animation = owner.animation_data
    if animation is None or animation.action is None or animation.action_slot is None:
        return None
    return anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)


def _forget(obj, path):
    bag = _bag_of(obj)
    for curve in [c for c in bag.fcurves if c.data_path.startswith(path)] if bag is not None else ():
        bag.fcurves.remove(curve)


def _input(modifier, name):
    """An input of a node modifier by its name, and the way to it."""
    item = next(item for item in modifier.node_group.interface.items_tree if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name)
    return getattr(modifier.properties.inputs, item.identifier), 'modifiers["{:s}"].properties.inputs.{:s}.value'.format(modifier.name, item.identifier)


def _tree(name, sockets):
    """A new group of nodes for a modifier: its weave, its inputs by name, and its end."""
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.is_modifier = True
    for socket, kind in (("Geometry", 'Geometry'), *sockets):
        tree.interface.new_socket(socket, in_out='INPUT', socket_type='NodeSocket' + kind)
    tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    w = Weave(tree)
    start, end = tree.nodes.new('NodeGroupInput'), tree.nodes.new('NodeGroupOutput')
    return w, start.outputs, end.inputs[0]


# -----------------------------------------------------------------------------
# Hair

def _swinging():
    """The nodes that turn every strand about its root, towards where it is pulled."""
    name = "Aratasi hair that swings freely"
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    w, into, end = _tree(name, (("Quick", 'Vector'), ("Slow", 'Vector'), ("Flutter", 'Float'), ("Down", 'Vector'), ("Bends after", 'Float'),
                                ("Head", 'Vector'), ("Head size", 'Vector'), ("Neck", 'Float'), ("Chin", 'Float'), ("Body", 'Object')))
    place = w.out('GeometryNodeInputPosition')
    first = w.node('GeometryNodePointsOfCurve').outputs["Point Index"]
    root = w.out('GeometryNodeFieldAtIndex', (("Index", first), ("Value", place)), data_type='FLOAT_VECTOR', domain='POINT')
    root = w.out('GeometryNodeFieldOnDomain', ((0, root),), data_type='FLOAT_VECTOR', domain='CURVE')
    curve = w.node('GeometryNodeCurveOfPoint').outputs["Curve Index"]
    chance = [w.out('FunctionNodeRandomValue', (("ID", curve), ("Seed", seed)), data_type='FLOAT') for seed in (3, 7)]
    share = w.node('ShaderNodeMix', data_type='VECTOR')
    for key, value in (("Factor", chance[0]), ("A", into["Quick"]), ("B", into["Slow"])):
        w.tree.links.new(value, next(s for s in share.inputs if s.enabled and s.name == key))
    pull = next(s for s in share.outputs if s.enabled)
    pull = w.scaled(pull, w.math('ADD', 0.85, w.math('MULTIPLY', chance[1], 0.3)))
    # The wind plays with single strands. It is asked once for each of them: for each of their million points it would take half a second.
    time = w.node('GeometryNodeInputSceneTime').outputs["Seconds"]
    play = w.node('ShaderNodeTexNoise', (("Vector", w.scaled(root, 38.0)), ("W", w.math('MULTIPLY', time, 2.3)), ("Scale", 1.0), ("Detail", 2.0)), noise_dimensions='4D')
    play = w.vector('SUBTRACT', play.outputs["Color"], (0.5, 0.5, 0.5))
    pull = w.vector('ADD', pull, w.scaled(play, into["Flutter"]))
    pull = w.out('GeometryNodeFieldOnDomain', ((0, pull),), data_type='FLOAT_VECTOR', domain='CURVE')
    goal = w.vector('NORMALIZE', w.vector('ADD', into["Down"], pull))
    axis = w.vector('CROSS_PRODUCT', into["Down"], goal)
    straight = w.node('ShaderNodeVectorMath', ((0, into["Down"]), (1, goal)), operation='DOT_PRODUCT').outputs["Value"]
    angle = w.math('ARCCOSINE', w.math('MINIMUM', w.math('MAXIMUM', straight, -1.0), 1.0))
    along = w.node('GeometryNodeSplineParameter').outputs["Length"]
    gives = w.math('SUBTRACT', 1.0, w.math('EXPONENT', w.math('MULTIPLY', w.math('DIVIDE', along, into["Bends after"]), -1.0)))
    gives = w.math('MULTIPLY', gives, w.out('GeometryNodeInputNamedAttribute', (("Name", FREE),), data_type='FLOAT'))
    turn = w.out('FunctionNodeAxisAngleToRotation', (("Axis", axis), ("Angle", w.math('MULTIPLY', angle, gives))))
    # Piece by piece from the root on, so that no strand gets longer.
    index = w.out('GeometryNodeInputIndex')
    before = w.out('GeometryNodeFieldAtIndex', (("Index", w.math('SUBTRACT', index, 1.0)), ("Value", place)), data_type='FLOAT_VECTOR', domain='POINT')
    begins = w.out('FunctionNodeCompare', ((0, along), (1, 0.0)), data_type='FLOAT', operation='GREATER_THAN')
    piece = w.out('GeometryNodeSwitch', (("Switch", begins), ("False", (0.0, 0.0, 0.0)), ("True", w.vector('SUBTRACT', place, before))), input_type='VECTOR')
    piece = w.out('FunctionNodeRotateVector', (("Vector", piece), ("Rotation", turn)))
    hang = w.node('GeometryNodeAccumulateField', (("Value", piece), ("Group ID", curve)), data_type='FLOAT_VECTOR', domain='POINT').outputs["Leading"]
    there = w.vector('ADD', root, hang)
    # Outside the skull, which is nearly an egg.
    off = w.vector('DIVIDE', w.vector('SUBTRACT', there, into["Head"]), into["Head size"])
    far = w.node('ShaderNodeVectorMath', ((0, off),), operation='LENGTH').outputs["Value"]
    out = w.vector('ADD', into["Head"], w.vector('MULTIPLY', w.scaled(off, w.math('DIVIDE', 1.0, w.math('MAXIMUM', far, 0.001))), into["Head size"]))
    high = w.out('FunctionNodeCompare', ((0, w.node('ShaderNodeSeparateXYZ', ((0, there),)).outputs[2]), (1, into["Neck"])), data_type='FLOAT', operation='GREATER_THAN')
    deep = w.out('FunctionNodeCompare', ((0, far), (1, 1.0)), data_type='FLOAT', operation='LESS_THAN')
    loose = w.out('FunctionNodeCompare', ((0, along), (1, 0.0)), data_type='FLOAT', operation='GREATER_THAN')
    inside = w.out('FunctionNodeBooleanMath', ((0, w.out('FunctionNodeBooleanMath', ((0, high), (1, deep)), operation='AND')), (1, loose)), operation='AND')
    there = w.out('GeometryNodeSwitch', (("Switch", inside), ("False", there), ("True", out)), input_type='VECTOR')
    move = w.node('GeometryNodeSetPosition', (("Geometry", into["Geometry"]), ("Position", there)))
    # And outside the body, for hair that reaches the shoulders. Some points of the skin there are enough: to search all of it takes a second.
    skin = w.node('GeometryNodeObjectInfo', (("Object", into["Body"]),), transform_space='RELATIVE').outputs["Geometry"]
    around = w.out('GeometryNodeInputNamedAttribute', (("Name", NEAR_HAIR),), data_type='BOOLEAN')
    looks = w.node('GeometryNodeCaptureAttribute', (("Geometry", skin),), domain='POINT')
    looks.capture_items.new('VECTOR', "Facing")
    w.tree.links.new(w.out('GeometryNodeInputNormal'), looks.inputs["Facing"])
    few = w.out('GeometryNodeMeshToPoints', (("Mesh", looks.outputs["Geometry"]), ("Selection", around), ("Radius", 0.001)), mode='VERTICES')
    now = w.out('GeometryNodeInputPosition')
    nearest = w.out('GeometryNodeSampleNearest', (("Geometry", few), ("Sample Position", now)), domain='POINT')
    near, facing = (w.out('GeometryNodeSampleIndex', (("Geometry", few), ("Value", field), ("Index", nearest)), data_type='FLOAT_VECTOR', domain='POINT')
                    for field in (w.out('GeometryNodeInputPosition'), looks.outputs["Facing"]))
    height = w.node('ShaderNodeVectorMath', ((0, w.vector('SUBTRACT', now, near)), (1, facing)), operation='DOT_PRODUCT').outputs["Value"]
    lift = w.math('MAXIMUM', w.math('SUBTRACT', 0.002, height), 0.0)
    below = w.out('FunctionNodeCompare', ((0, w.node('ShaderNodeSeparateXYZ', ((0, now),)).outputs[2]), (1, into["Chin"])), data_type='FLOAT', operation='LESS_THAN')
    clear = w.node('GeometryNodeSetPosition', (("Geometry", move.outputs[0]), ("Selection", below), ("Offset", w.scaled(facing, lift))))
    w.tree.links.new(clear.outputs[0], end)
    return w.tree


def _long(hair):
    """How long the strands are, in metres in the scene."""
    data = hair.data
    points = np.empty(len(data.points) * 3, np.float32)
    data.points.foreach_get("position", points)
    points = points.reshape(-1, 3)
    starts = np.array([curve.first_point_index for curve in data.curves[:4000]])
    ends = np.append(starts[1:], starts[-1] + data.curves[len(starts) - 1].points_length)
    lengths = [np.linalg.norm(np.diff(points[a:b], axis=0), axis=1).sum() for a, b in zip(starts, ends)]
    return float(np.median(lengths)) * hair.matrix_world.median_scale, points[starts].mean(axis=0)


def _hangs(hair, scale):
    """Tell every point of the hair whether it lies on the head, which carries it along, or hangs free."""
    data = hair.data
    count = len(data.points)
    free = np.ones(count, np.float32)
    if scale:
        points = np.empty(count * 3, np.float32)
        data.points.foreach_get("position", points)
        off = (points.reshape(-1, 3) / scale - np.array((0, 0.014, 1.656))) / np.array((0.0765, 0.0955, 0.0935))
        high = (np.linalg.norm(off, axis=1) - 1) * 0.088
        free = np.clip((high - 0.006) / 0.03, 0, 1).astype(np.float32)
        steps = {curve.points_length for curve in data.curves[:200]}
        if len(steps) == 1 and count % min(steps) == 0:  # What hangs once does not lie down again further on.
            free = np.maximum.accumulate(free.reshape(-1, min(steps)), axis=1).ravel()
        free = np.maximum(free, 0.12)
    kept = data.attributes.get(FREE) or data.attributes.new(FREE, 'FLOAT', 'POINT')
    kept.data.foreach_set("value", free)


def _around(figure, chin, long_):
    """Mark some points of the skin that hair of this length can reach below the chin, about 6 mm from one to the next."""
    data = figure.data
    count = len(data.vertices)
    places = np.empty(count * 3, np.float32)
    data.vertices.foreach_get("co", places)
    places = places.reshape(-1, 3)
    reached = np.flatnonzero((places[:, 2] < chin + 0.04) & (places[:, 2] > chin - long_ - 0.1))
    _cells, first = np.unique(np.floor(places[reached] / 0.006).astype(np.int64) @ np.array((1, 100_003, 100_003 ** 2)), return_index=True)
    chosen = np.zeros(count, bool)
    chosen[reached[first]] = True
    kept = data.attributes.get(NEAR_HAIR)
    if kept is not None:  # Other hair on the same head may be longer.
        before = np.empty(count, bool)
        kept.data.foreach_get("value", before)
        chosen |= before
    else:
        kept = data.attributes.new(NEAR_HAIR, 'BOOLEAN', 'POINT')
    kept.data.foreach_set("value", chosen)
    return int(chosen.sum())


def _carrier(hair):
    """What carries the roots, as a function that gives the way from the hair's own directions to the scene at this moment."""
    rig = skeleton.of(hair)
    if rig is not None and hair.parent_type != 'BONE':
        def by_head(rig=rig, hair=hair):
            bone = rig.pose.bones["head"]
            return hair.matrix_world @ bone.matrix @ rig.data.bones["head"].matrix_local.inverted()
        return by_head
    return lambda: hair.matrix_world.copy()


def gusts(seconds, seed=0):
    """How strong the wind is from moment to moment, about 1 on average."""
    seconds = np.asarray(seconds, float)
    waves = sum(share * np.sin(math.tau * pace * seconds + turn + seed) for share, pace, turn in ((0.2, 0.13, 0.4), (0.16, 0.31, 2.1), (0.1, 0.72, 4.4), (0.05, 1.7, 1.2)))
    return np.maximum(1 + waves, 0.15)


@contextlib.contextmanager
def _still(hair):
    shown = [m for m in hair.modifiers if m.show_viewport]
    try:
        for modifier in shown:
            modifier.show_viewport = False
        yield
    finally:
        for modifier in shown:
            modifier.show_viewport = True


def _pendulum(goal, long_, damping, dt):
    """Follow ``goal`` (rows for each moment) as something that hangs by ``long_`` metres does."""
    pace = math.sqrt(_G / max(0.62 * long_, 0.004))
    parts = max(int(math.ceil(pace * dt / 0.12)), 1)
    h = dt / parts
    now, speed = goal[0].copy(), np.zeros(3)
    rows = [now.copy()]
    for a, b in zip(goal, goal[1:]):
        for i in range(parts):
            aim = a + (b - a) * ((i + 1) / parts)
            speed += (pace * pace * (aim - now) - 2 * damping * pace * speed) * h
            now += speed * h
        rows.append(now.copy())
    return np.array(rows)


def swings(hair):
    return next((m for m in hair.modifiers if m.type == 'NODES' and m.name.startswith(SWING)), None)


def swing(hair, first, last, wind=None):
    """Let hair follow what carries it, from frame ``first`` to ``last``. Returns how far it leans at most, in degrees, and how long it is."""
    scene, view = bpy.context.scene, bpy.context.view_layer
    long_, middle = _long(hair)
    if long_ < _SHORT:
        raise ToolError("{:s} is {:.2g} mm long; hair that short stands by itself. It has to be 12 mm or longer to swing".format(one_line(hair.name), long_ * 1000))
    rate = scene.render.fps / scene.render.fps_base
    frames = np.arange(first, last + 1)
    if not 2 <= len(frames) <= 20_000:
        raise ToolError("hair can swing over 2 to 20000 frames, not {:d}".format(len(frames)))
    carried, keep = _carrier(hair), scene.frame_current
    rig = skeleton.of(hair)
    heavy = [o for o in (rig.children_recursive if rig is not None else ()) if o.type in {'MESH', 'CURVES'} and o != hair]
    ways = []
    try:
        with skeleton.lightly(rig), _still(hair), acting.out_of_sight(heavy):
            for frame in frames:
                scene.frame_set(int(frame))
                view.update()
                ways.append(np.array(carried()))
    finally:
        scene.frame_set(keep)
    ways = np.array(ways)
    size = np.linalg.norm(ways[0][:3, 0])
    turns, places = ways[:, :3, :3] / size, ways[:, :3, :3] @ middle + ways[:, :3, 3]
    # What pulls: weight, and the push of being moved along. A jerk of one frame is no real push.
    push = np.zeros_like(places)
    if len(frames) > 4:
        push[1:-1] = (places[2:] - 2 * places[1:-1] + places[:-2]) * rate * rate
        push = np.stack([np.convolve(np.pad(push[:, i], 2, mode="edge"), (0.1, 0.24, 0.32, 0.24, 0.1), mode="valid") for i in range(3)], axis=1)
    strong = np.linalg.norm(push, axis=1, keepdims=True)
    push *= np.minimum(1, 2.5 * _G / np.maximum(strong, 1e-6))
    pull = np.array((0, 0, -1.0)) - push / _G
    blows = np.array(wind if wind is not None else scene.get(AIR, (0, 0, 0)), float)
    speed = float(np.linalg.norm(blows))
    gust = gusts(frames / rate)
    if speed > 0:
        pull = pull + blows / speed * (speed / 6.0) ** 1.4 * gust[:, None]
    down = np.array((0, 0, -1.0)) if rig is not None else turns[0].T @ np.array((0, 0, -1.0))
    goal = np.einsum("nji,nj->ni", turns, pull) - down
    # Before the film begins it has hung there for a while.
    damping = float(np.interp(long_, (0.02, 0.1, 0.4), (0.5, 0.3, 0.2)))
    quick, slow = (_pendulum(goal, long_ * by, damping, 1 / rate) for by in (0.7, 1.25))
    modifier = swings(hair)
    if modifier is None:
        modifier = hair.modifiers.new(SWING, 'NODES')
        hair.modifiers.move(len(hair.modifiers) - 1, 0)
    modifier.node_group = _swinging()
    figure = skeleton.body(rig) if rig is not None else None
    own = float(figure.get("aratasi_scale", 1.0)) if figure is not None else 0.0
    for name, value in (("Down", down), ("Bends after", _BENDS / size), ("Head", np.array((0, 0.014, 1.656)) * own), ("Head size", np.maximum(np.array((0.0772, 0.0962, 0.0942)) * own, 1e-5)),
                        ("Neck", 1.6 * own if own else 1e9), ("Chin", 1.535 * own if own and long_ > 0.1 else -1e9)):
        _input(modifier, name)[0].value = float(value) if np.ndim(value) == 0 else [float(v) for v in value]
    _hangs(hair, own)
    if figure is not None and long_ > 0.1:
        _around(figure, 1.535 * own, long_ / size)
    _input(modifier, "Body")[0].value = figure if figure is not None and long_ > 0.1 else None
    for name, table in (("Quick", quick), ("Slow", slow), ("Flutter", (0.05 * min(speed, 12) * gust)[:, None])):
        socket, path = _input(modifier, name)
        _forget(hair, path)
        socket.value = float(table[0, 0]) if name == "Flutter" else [float(v) for v in table[0]]
        if np.ptp(table, axis=0).max() > 1e-4:
            _write(hair, path, frames, table, 0.004)
    hair.update_tag()
    lean = [math.degrees(math.acos(float(np.clip(np.dot(down, v / max(np.linalg.norm(v), 1e-9)), -1, 1)))) for v in down + (quick + slow) / 2]
    return max(lean), long_


# -----------------------------------------------------------------------------
# Plants

def _leaning(w, time, place, wind, speed, wide, pace):
    """Gusts that travel with the wind: from about 0 to 1 at a place."""
    moved = w.vector('SUBTRACT', w.scaled(place, 1.0), w.scaled(wind, w.math('MULTIPLY', time, 0.8)))
    noise = w.node('ShaderNodeTexNoise', (("Vector", w.vector('DIVIDE', moved, w.node('ShaderNodeCombineXYZ', ((0, wide), (1, wide), (2, wide))).outputs[0])),
                                          ("W", w.math('MULTIPLY', time, pace)), ("Scale", 1.0), ("Detail", 2.0)), noise_dimensions='4D')
    return w.ramp(noise.outputs["Fac"] if "Fac" in noise.outputs else noise.outputs[0], 0.28, 0.72)


def _in_leaves():
    """The nodes that bend one plant and let its leaves tremble."""
    name = "Aratasi wind in the leaves"
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    w, into, end = _tree(name, (("Wind", 'Vector'), ("Height", 'Float'), ("Lean", 'Float'), ("Sway", 'Float'), ("Tremble", 'Float'), ("Pace", 'Float')))
    time = w.node('GeometryNodeInputSceneTime').outputs["Seconds"]
    place = w.out('GeometryNodeInputPosition')
    high = w.math('DIVIDE', w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs[2], into["Height"])
    high = w.math('MAXIMUM', high, 0.0)
    way = w.vector('NORMALIZE', into["Wind"])
    beat = w.node('ShaderNodeTexNoise', (("W", w.math('MULTIPLY', time, into["Pace"])), ("Scale", 1.0), ("Detail", 1.0)), noise_dimensions='1D').outputs[0]
    beat = w.math('MULTIPLY', w.math('SUBTRACT', beat, 0.5), 2.0)
    bent = w.math('ADD', into["Lean"], w.math('MULTIPLY', beat, into["Sway"]))  # Radians at the top.
    aside = w.math('MULTIPLY', w.math('MULTIPLY', bent, into["Height"]), w.math('POWER', high, 1.7))
    shift = w.scaled(way, aside)
    sink = w.math('MULTIPLY', w.math('MULTIPLY', w.math('ABSOLUTE', aside), w.math('ABSOLUTE', bent)), -0.5)
    shift = w.vector('ADD', shift, w.node('ShaderNodeCombineXYZ', ((2, sink),)).outputs[0])
    for scale, pace, much, reach in ((3.2, 0.9, 0.9, 1.0), (26.0, 3.1, 0.16, 0.6)):  # Branches, then leaves.
        noise = w.node('ShaderNodeTexNoise', (("Vector", w.scaled(place, w.math('DIVIDE', scale, into["Height"]))), ("W", w.math('MULTIPLY', w.math('MULTIPLY', time, into["Pace"]), pace * 2)),
                                              ("Scale", 1.0), ("Detail", 0.0)), noise_dimensions='4D')
        far = w.math('MULTIPLY', w.math('MULTIPLY', into["Tremble"], w.math('MULTIPLY', into["Height"], much)), w.math('POWER', high, reach))
        shift = w.vector('ADD', shift, w.scaled(w.vector('SUBTRACT', noise.outputs["Color"], (0.5, 0.5, 0.5)), far))
    move = w.node('GeometryNodeSetPosition', (("Geometry", into["Geometry"]), ("Offset", shift)))
    w.tree.links.new(move.outputs[0], end)
    return w.tree


def _over_field():
    """The nodes that let many plants give way, in waves that run with the wind."""
    name = "Aratasi wind over the field"
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    w, into, end = _tree(name, (("Wind", 'Vector'), ("Height", 'Float'), ("Lean", 'Float'), ("Pace", 'Float')))
    time = w.node('GeometryNodeInputSceneTime').outputs["Seconds"]
    place = w.out('GeometryNodeInputPosition')
    wave = _leaning(w, time, place, into["Wind"], None, w.math('ADD', w.math('MULTIPLY', into["Height"], 6.0), 1.5), 0.35)
    angle = w.math('MULTIPLY', into["Lean"], w.math('ADD', 0.35, w.math('MULTIPLY', wave, 1.1)))
    axis = w.vector('CROSS_PRODUCT', (0, 0, 1), w.vector('NORMALIZE', into["Wind"]))
    turn = w.out('FunctionNodeAxisAngleToRotation', (("Axis", axis), ("Angle", angle)))
    turned = w.node('GeometryNodeRotateInstances', (("Instances", into["Geometry"]), ("Rotation", turn), ("Pivot Point", place), ("Local Space", False)))
    w.tree.links.new(turned.outputs[0], end)
    return w.tree


def plants(scene):
    """Everything that ``grow`` made, as ``(thing, kind, whether it shows many)``."""
    from .. import copies
    found = []
    for obj in scene.objects:
        kind = obj.get("aratasi_plant") or obj.get("aratasi_grown")
        if obj.type == 'MESH' and kind in _YIELDS:
            found.append((obj, kind, copies.TAG in obj))
    return found


def blow(things, wind):
    """Put wind into plants. ``things`` are rows of :func:`plants`. No wind takes it away. Returns how far the most yielding one leans."""
    from .. import copies
    speed = Vector(wind).length
    most, moved = 0.0, 0
    for obj, kind, many in things:
        old = next((m for m in obj.modifiers if m.type == 'NODES' and m.name.startswith(WIND)), None)
        yields = _YIELDS[kind]
        if not yields or speed < 0.01:
            if old is not None:
                obj.modifiers.remove(old)
            continue
        lean = min(yields * speed ** 2, _MOST) if yields * speed ** 2 < 0.5 * _MOST else _MOST * (1 - 0.5 * math.exp(-(yields * speed ** 2 / (0.5 * _MOST) - 1)))
        source = copies.sources(obj)[0][0] if many else obj
        height = max(source.dimensions.z, 1e-3) / max(source.matrix_world.median_scale, 1e-9)
        if old is None:
            old = obj.modifiers.new(WIND, 'NODES')
        old.node_group = _over_field() if many else _in_leaves()
        into = (obj.matrix_world.to_3x3().normalized()).inverted()
        shown = bool(copies.shown_by(obj)) if not many else False
        angle = math.radians(lean)
        values = {"Wind": [float(v) for v in into @ Vector(wind)], "Height": float(height), "Lean": angle * (0.0 if shown else 0.7),
                  "Pace": float(min(1.1 / math.sqrt(max(height, 0.02)), 3.0))}
        if many:
            values["Lean"] = angle
        else:
            values.update({"Sway": angle * 0.5, "Tremble": float(min(0.012 * speed ** 0.8, 0.09)) * (0.6 if kind in {'GRASS', 'FLOWERS'} else 1.0)})
        for name, value in values.items():
            _input(old, name)[0].value = value
        obj.update_tag()
        most, moved = max(most, lean), moved + 1
    return most, moved


def still(hair):
    """Take the swinging away again."""
    modifier = swings(hair)
    if modifier is not None:
        _forget(hair, 'modifiers["{:s}"]'.format(modifier.name))
        hair.modifiers.remove(modifier)
