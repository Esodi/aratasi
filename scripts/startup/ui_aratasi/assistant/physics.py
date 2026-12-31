# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What nature does by itself: things fall, cloth hangs, jelly wobbles, water runs, smoke rises, rain and snow come down.

Each kind is set up with values that fit the size and the weight of the thing, then worked out to
the end, and then measured: where things came to rest, whether something fell through the floor,
whether water got lost. What the simulation says about itself is not enough: it reports success
for a jelly that has collapsed to a pancake.
"""

import math
import os
import shutil
import tempfile

import bpy
import numpy as np
from mathutils import Quaternion, Vector

from .. import lighting, materials, motion, stages
from .base import ToolError, find, one_line, rounded, vector

KINDS = ('FALL', 'CLOTH', 'JELLY', 'WATER', 'SMOKE', 'FIRE', 'RAIN', 'SNOW')
PINS = ('NONE', 'TOP', 'CORNERS', 'LEFT', 'RIGHT')
TAG_AROUND = lighting.AROUND
TAG = "aratasi_physics"  # On whatever was made or changed for a simulation: its kind.
_FROM = "aratasi_from"  # On water, smoke and fire: the names of what it comes from.
_MOST_THINGS = 2000
_STEPS = 60  # Between two frames, for small things.
_LED = 3  # For so many frames a thrown thing is led; let go after two, it has no speed yet and drops.


def _rate():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def _points(obj):
    seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = seen.to_mesh()
    values = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", values)
    seen.to_mesh_clear()
    into = np.array(obj.matrix_world)
    return values.reshape(-1, 3) @ into[:3, :3].T + into[:3, 3]


def _meshes(names, what):
    found = []
    for name in names:
        obj = find(name)
        if obj.type != 'MESH' or not len(obj.data.vertices):
            raise ToolError("{:s} is no shape that can {:s}; object.convert makes one from curves and text".format(one_line(obj.name), what))
        found.append(obj)
    return list(dict.fromkeys(found))


def _still(things, args):
    """What stands still and is hit: what was named, or whatever the things are near."""
    if args.get("against"):
        return [obj for obj in _meshes(args["against"], "be hit") if obj not in things]
    found = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or obj in things or not obj.visible_get() or not len(obj.data.polygons) or TAG in obj and obj[TAG] in {'WATER', 'SMOKE', 'FIRE', 'RAIN', 'SNOW'}:
            continue
        if "aratasi_landmarks" in obj or len(obj.data.vertices) > 200_000:
            continue
        found.append(obj)
    return found


def _floor(things):
    """A floor to land on, if there is nothing at all below."""
    low = min(motion._bounds(obj)[0].z for obj in things)
    size = max(max(motion._bounds(obj)[1] - motion._bounds(obj)[0]) for obj in things)
    middle = sum((obj.matrix_world.translation for obj in things), Vector()) / len(things)
    height = min(low, 0.0)
    reach = max(size * 20, (Vector(middle[:2]).length + size) * 2, 10.0)
    mesh = bpy.data.meshes.new("Ground")
    thick = max(size * 0.5, 0.1)
    corners = [(x, y, z) for z in (-thick / 2, thick / 2) for y in (-reach, reach) for x in (-reach, reach)]
    mesh.from_pydata(corners, [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    floor = bpy.data.objects.new("Ground", mesh)
    floor.location = (middle.x, middle.y, height - thick / 2)  # Counted from its middle, so that it is a plain box for the engine.
    bpy.context.scene.collection.objects.link(floor)
    bpy.context.view_layer.update()
    return floor


def _below(things, still):
    """Whether something is under every one of the things."""
    if not still:
        return False
    for obj in things:
        low, high = motion._bounds(obj)
        middle = (low + high) / 2
        if not any(a.x <= middle.x <= b.x and a.y <= middle.y <= b.y and a.z < high.z for a, b in map(motion._bounds, still)):
            return False
    return True


def _as_command(obj, others=()):
    view = bpy.context.view_layer
    for other in view.objects:
        other.select_set(other == obj or other in others)
    view.objects.active = obj


def _box_like(obj):
    """Whether a shape fills the box around it, so that the box is exact and quick."""
    mesh = obj.data
    if len(mesh.vertices) != 8 or len(mesh.polygons) != 6:
        return False
    box = np.array([c[:] for c in obj.bound_box])
    points = np.empty(24, np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    size = max(np.ptp(box, axis=0).max(), 1e-9)
    if np.abs(box.mean(axis=0)).max() > 1e-3 * size:
        return False  # The engine puts a box around the place the thing is counted from, and not around its middle.
    return all(np.abs(box - p).max(axis=1).min() < 1e-4 * size for p in points)


def _round_like(obj):
    points = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3) * np.array(obj.matrix_world.to_scale())
    middle = (points.max(axis=0) + points.min(axis=0)) / 2
    if np.abs(middle).max() > 1e-3 * max(np.ptp(points, axis=0).max(), 1e-9):
        return False
    far = np.linalg.norm(points - middle, axis=1)
    return len(points) > 40 and far.max() - far.min() < 0.02 * far.max()


# Kilograms in a cubic metre, a little less for what is mostly hollow.
_DENSE = {'METAL': 7800, 'STONE': 2400, 'GLASS': 2500, 'WOOD': 600, 'RUBBER': 500, 'PLASTIC': 400, 'SOFT': 150}


def _weights(things, args):
    """What everything weighs: as it was asked for, or as what it is made of does. Returns kilograms by name, and that in words."""
    from . import sounds  # It needs this module itself.
    asked, found, words = {}, {}, {}
    for row in args.get("weights") or ():
        if not 1e-6 <= row["kg"] <= 1e7:
            raise ToolError("kg has to be from 1e-06 to 1e+07")
        asked[find(row["name"]).name] = row["kg"]
    strange = [name for name in asked if name not in {obj.name for obj in things}]
    if strange:
        raise ToolError("weights names {:s}, which is not among the things that fall; add it to names".format(_some(strange)))
    for obj in things:
        size, stuff = motion._bounds(obj)[1] - motion._bounds(obj)[0], sounds._stuff(obj)
        volume = max(size.x * size.y * size.z, 1e-12) * (0.52 if _round_like(obj) and not _box_like(obj) else 1.0)
        found[obj.name] = max(asked.get(obj.name, args.get("weight", volume * _DENSE[stuff])), 1e-3)
        why = "" if obj.name in asked or "weight" in args else ", as {:s} does".format({'SOFT': "something soft"}.get(stuff, stuff.lower()))
        words.setdefault("{:.3g} kg{:s}".format(found[obj.name], why), []).append(obj.name)
    return found, "; ".join("{:s} weigh{:s} {:s}{:s}".format(_some(names), "s" if len(names) == 1 else "", "" if len(names) == 1 else "each ", kg) for kg, names in list(words.items())[:6])


def _fall(things, still, args, frames):
    """Set up and work out solid things. Returns what they weigh, in words."""
    scene = bpy.context.scene
    if len(things) > _MOST_THINGS:
        raise ToolError("{:d} things are more than can fall at once; {:d} is the most".format(len(things), _MOST_THINGS))
    weights, told = _weights(things, args)
    times = _enlarging(things)
    if times > 1:
        _fall_enlarged(things, still, args, frames, weights, times)
        return told
    world = scene.rigidbody_world
    if world is None:
        with bpy.context.temp_override(scene=scene):
            bpy.ops.rigidbody.world_add()
        world = scene.rigidbody_world
    if world.collection is None:
        world.collection = bpy.data.collections.new("Things that fall")
    if world.point_cache.is_baked:
        with bpy.context.temp_override(scene=scene, point_cache=world.point_cache):
            bpy.ops.ptcache.free_bake()
    world.enabled = True
    smallest = min(min(max(v, 1e-9) for v in motion._bounds(o)[1] - motion._bounds(o)[0]) for o in things)
    # Small and quick things need small steps, or they pass through each other between two of them.
    world.substeps_per_frame = int(min(max(20, math.ceil(0.6 / max(smallest, 1e-3))), 160))
    world.solver_iterations = 30
    world.point_cache.frame_start, world.point_cache.frame_end = int(frames[0]), int(frames[-1])
    world.effector_weights.gravity = 1.0
    push = vector(args["push"], "push") if "push" in args else None
    for obj in things + still:
        falls = obj in things
        if obj.parent is not None and falls:
            place = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = place
        if obj.name not in world.collection.objects:
            world.collection.objects.link(obj)
        body = obj.rigid_body
        if body is None:
            _as_command(obj)
            bpy.ops.rigidbody.object_add(type='ACTIVE' if falls else 'PASSIVE')
            body = obj.rigid_body
        body.type = 'ACTIVE' if falls else 'PASSIVE'
        body.collision_shape = 'BOX' if _box_like(obj) else 'SPHERE' if _round_like(obj) else 'CONVEX_HULL' if falls and not args.get("exact") else 'MESH'
        if body.collision_shape == 'MESH':
            body.mesh_source = 'FINAL'
        size = motion._bounds(obj)[1] - motion._bounds(obj)[0]
        body.use_margin = True
        body.collision_margin = min(0.001, 0.01 * max(min(size), 1e-4)) if body.collision_shape != 'MESH' else min(0.002, 0.01 * smallest)
        body.friction, body.restitution = args.get("friction", 0.6), args.get("bounce", 0.1)
        body.linear_damping, body.angular_damping = 0.04, 0.1
        if falls:
            body.mass = weights[obj.name]
            body.use_deactivation = True
            for path, count in (("location", 3), ("rotation_euler", 3), ("rigid_body.kinematic", 1)):
                for i in range(count):
                    _unsaved(obj, path, i)
            body.kinematic = False
        elif motion.pose_frames(obj) or obj.parent is not None:
            body.kinematic = True  # Something that moves by itself pushes the others.
        obj[TAG] = 'FALL'
    if push is not None:
        # Led for a moment, it leaves with the speed it had: that is how a throw is told to the simulation. The way it is
        # led on goes on past the moment it is let go, or it would have stopped by then.
        by = push / _rate()
        for obj in _pushed(things, args):
            start = obj.location.copy()
            for frame, share in ((frames[0], 0), (frames[0] + 6, 6)):
                obj.location = start + by * share
                obj.keyframe_insert("location", frame=int(frame))
            for curve in motion.fcurves(obj):
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
            obj.location = start
            body = obj.rigid_body
            body.kinematic = True
            body.keyframe_insert("kinematic", frame=int(frames[0]))
            body.kinematic = False
            body.keyframe_insert("kinematic", frame=int(frames[0]) + _LED)
            body.kinematic = True
    _bake(world.point_cache)
    return told


_ROOM = 0.6  # The engine is right for things from about this size on. What is smaller creeps and rocks for ever instead of coming to rest.


def _enlarging(things):
    """How many times larger small things have to be worked out; 1 if they can stay as they are."""
    if len(things) > 400:
        return 1.0  # Saving the movement of so many takes too long, and nobody looks at a single one.
    smallest = min(min(max(v, 1e-9) for v in motion._bounds(o)[1] - motion._bounds(o)[0]) for o in things)
    return min(_ROOM / smallest, 400.0) if smallest < 0.5 * _ROOM else 1.0


def _fall_enlarged(things, still, args, frames, weights, times):
    """
    Small things that fall, worked out ``times`` as large with that much more gravity in a world of their own, which takes
    exactly as long as in the small. What came of it is saved as their movement, so that it stays as it is.
    """
    from . import breaking, breeze  # They need this module themselves.
    main = bpy.context.scene
    push = Vector(vector(args["push"], "push")) if "push" in args else None
    pushed = _pushed(things, args) if push is not None else []
    for obj in things:
        if obj.parent is not None:
            place = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = place
        for path, count in (("location", 3), ("rotation_euler", 3), ("rotation_quaternion", 4)):
            for i in range(count):
                _unsaved(obj, path, i)
    if main.rigidbody_world is not None and main.rigidbody_world.collection is not None:
        for obj in things:  # Of an earlier time, when it was larger. It would hold it where it was then.
            if obj.name in main.rigidbody_world.collection.objects:
                main.rigidbody_world.collection.objects.unlink(obj)
    bpy.context.view_layer.update()
    ways = breaking._collider_ways(still, frames)
    scene = bpy.data.scenes.new("aratasi falling")
    made, meshes, bodies = [], [], []
    try:
        scene.render.fps, scene.render.fps_base = main.render.fps, main.render.fps_base
        scene.gravity, scene.use_gravity = Vector(main.gravity) * times, main.use_gravity
        begins, ends = 1, len(frames)
        scene.frame_start, scene.frame_end = begins, ends
        view = scene.view_layers[0]
        with bpy.context.temp_override(scene=scene, view_layer=view):
            bpy.ops.rigidbody.world_add()
        world = scene.rigidbody_world
        world.collection = bpy.data.collections.new("aratasi falling")
        world.point_cache.frame_start, world.point_cache.frame_end = begins, ends + 1
        world.substeps_per_frame, world.solver_iterations = _STEPS, 40

        def body_of(obj, falls, shape):
            made.append(obj)
            obj.rotation_mode = 'QUATERNION'
            scene.collection.objects.link(obj)
            world.collection.objects.link(obj)
            body = obj.rigid_body
            body.type, body.collision_shape = 'ACTIVE' if falls else 'PASSIVE', shape
            if shape == 'MESH':
                body.mesh_source = 'BASE'
            body.use_margin, body.collision_margin = True, 0.004
            body.friction, body.restitution = args.get("friction", 0.6), args.get("bounce", 0.1)
            body.linear_damping, body.angular_damping = 0.04, 0.1
            return body
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for obj in things:
            place, turn, scale = obj.matrix_world.decompose()
            mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
            meshes.append(mesh)
            points = np.empty(len(mesh.vertices) * 3, np.float32)
            mesh.vertices.foreach_get("co", points)
            points = points.reshape(-1, 3) * np.array(scale)
            middle = (points.min(axis=0) + points.max(axis=0)) / 2  # What it turns about, wherever it is counted from.
            mesh.vertices.foreach_set("co", ((points - middle) * times).astype(np.float32).ravel())
            mesh.update()
            copy = bpy.data.objects.new("falls", mesh)
            shape = 'BOX' if _box_like(obj) or _box_like(copy) else 'SPHERE' if _round_like(copy) else 'MESH' if args.get("exact") else 'CONVEX_HULL'
            body = body_of(copy, True, shape)
            copy.location, copy.rotation_quaternion = (place + turn @ Vector(middle)) * times, turn
            body.mass = weights[obj.name]
            body.use_deactivation = True
            body.deactivate_linear_velocity, body.deactivate_angular_velocity = 0.02 * times, 0.25
            if obj in pushed:
                start = copy.location.copy()
                for frame in (0, 6):
                    copy.location = start + push * times * frame / _rate()
                    copy.keyframe_insert("location", frame=begins + frame)
                for curve in motion.fcurves(copy):
                    for point in curve.keyframe_points:
                        point.interpolation = 'LINEAR'
                copy.location = start
                for frame, led in ((0, True), (_LED, False)):
                    body.kinematic = led
                    body.keyframe_insert("kinematic", frame=begins + frame)
            bodies.append((copy, Vector(middle)))
        for obj, (mesh, places, turns, scale) in ways.items():
            meshes.append(mesh)
            copy = bpy.data.objects.new("still", mesh)
            body = body_of(copy, False, 'BOX' if _box_like(copy) else 'MESH')
            copy.location, copy.rotation_quaternion, copy.scale = Vector(places[0]) * times, turns[0], scale * times
            if len(places) > 1:
                own = begins + np.arange(len(places))
                breeze._write(copy, "location", own, np.array(places) * times, 1e-5 * times)
                breeze._write(copy, "rotation_quaternion", own, np.array(turns), 1e-5)
                body.kinematic = True
        table, turned = np.zeros((len(frames), len(things), 3)), np.zeros((len(frames), len(things), 4))
        with bpy.context.temp_override(scene=scene, view_layer=view):
            for f in range(len(frames)):
                scene.frame_set(begins + f)
                depsgraph = bpy.context.evaluated_depsgraph_get()
                for i, (copy, middle) in enumerate(bodies):
                    place = copy.evaluated_get(depsgraph).matrix_world
                    turn = place.to_quaternion()
                    table[f, i], turned[f, i] = (place.translation / times - turn @ middle)[:], turn[:]
    finally:
        collection = scene.rigidbody_world.collection if scene.rigidbody_world else None
        actions = [o.animation_data.action for o in made if o.animation_data and o.animation_data.action]
        for obj in made:
            bpy.data.objects.remove(obj)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
        for action in actions:
            bpy.data.actions.remove(action)
        bpy.data.scenes.remove(scene)
        if collection is not None:
            bpy.data.collections.remove(collection)
    for i, obj in enumerate(things):
        near = 2e-4 * max(max(obj.dimensions), 1e-6)
        breeze._write(obj, "location", frames, table[:, i], near)
        turns = [Quaternion(q) for q in turned[:, i]]
        for one, other in zip(turns, turns[1:]):
            other.make_compatible(one)
        if obj.rotation_mode == 'QUATERNION':
            breeze._write(obj, "rotation_quaternion", frames, np.array([q[:] for q in turns]), 2e-4)
        else:
            obj.rotation_mode = 'XYZ' if obj.rotation_mode == 'AXIS_ANGLE' else obj.rotation_mode
            angles = [turns[0].to_euler(obj.rotation_mode)]
            for q in turns[1:]:
                angles.append(q.to_euler(obj.rotation_mode, angles[-1]))
            breeze._write(obj, "rotation_euler", frames, np.array([e[:] for e in angles]), 5e-4)
        obj[TAG] = 'FALL'


def _unsaved(obj, path, index):
    from bpy_extras import anim_utils
    animation = obj.animation_data
    if animation is None or animation.action is None or animation.action_slot is None:
        return
    bag = anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)
    curve = bag.fcurves.find(path, index=index) if bag is not None else None
    if curve is not None:
        bag.fcurves.remove(curve)


def _pushed(things, args):
    chosen = [find(name) for name in args.get("pushed") or ()]
    wrong = [obj.name for obj in chosen if obj not in things]
    if wrong:
        raise ToolError("{:s} is pushed, but not among the names of what falls".format(_some(wrong)))
    return chosen or things


def _bake(cache_of=None):
    scene = bpy.context.scene
    scene.frame_set(scene.frame_start)
    if cache_of is not None:
        with bpy.context.temp_override(scene=scene, point_cache=cache_of):
            bpy.ops.ptcache.bake(bake=True)


def _watch(things, frames):
    """Where each of the things is, over time."""
    scene = bpy.context.scene
    table = np.zeros((len(frames), len(things), 3))
    turns = np.zeros((len(frames), len(things), 4))
    for f, frame in enumerate(frames):
        scene.frame_set(int(frame))
        for i, obj in enumerate(things):
            table[f, i] = obj.matrix_world.translation[:]
            turns[f, i] = obj.matrix_world.to_quaternion()[:]
    return table, turns


def _fallen(things, still, frames, start_sizes, pushed=()):
    """What came of things that fell, in words and warnings."""
    rate = _rate()
    table, turns = _watch(things, frames)
    steps = np.linalg.norm(np.diff(table, axis=0), axis=2) * rate
    turned = 2 * np.arccos(np.clip(np.abs((turns[1:] * turns[:-1]).sum(axis=2)), 0, 1)) * rate
    sizes = np.array(start_sizes)
    quiet = (steps < 0.02 * np.maximum(sizes, 0.05)) & (turned < 0.05)
    rest = []
    for i in range(len(things)):
        moving = np.nonzero(~quiet[:, i])[0]
        rest.append(int(frames[moving[-1] + 1]) if len(moving) else int(frames[0]))
    warnings = []
    restless = [things[i].name for i in range(len(things)) if rest[i] >= frames[-1] - 1]
    bottoms = [motion._bounds(obj)[0].z for obj in things]
    lowest = min((motion._bounds(obj)[0].z for obj in still), default=0.0)
    lost = [things[i].name for i in range(len(things)) if bottoms[i] < lowest - 1.0 * sizes[i]]
    burst = [things[i].name for i in range(len(things)) if len(steps) and steps[:3, i].max() > 3 + 9.81 * 4 / rate and things[i] not in pushed]
    if lost:
        warnings.append("{:s} fell past everything, to z {:.3g}. Put something under it, or name in against what it should land on".format(
            _some(lost), min(bottoms)))
    if burst:
        warnings.append("{:s} shot away at once, because it was inside something at the start. Leave a gap between things".format(_some(burst)))
    if restless and not lost:
        warnings.append("{:s} still {:s} moving at the last frame; give more seconds".format(_some(restless), "is" if len(restless) == 1 else "are"))
    moved = np.linalg.norm(table[-1] - table[0], axis=1)
    lines = ["{:s} comes to rest at frame {:d}, middle {!s}, bottom z {:.4g}".format(one_line(things[i].name), rest[i], rounded(Vector(table[-1, i])), bottoms[i])
             for i in range(min(len(things), 8)) if things[i].name not in restless]
    if len(things) > 8:
        lines.append("and {:d} more, all together spread over {:.3g} by {:.3g} m, the highest at z {:.3g}".format(
            len(things) - 8, np.ptp(table[-1, :, 0]), np.ptp(table[-1, :, 1]), max(motion._bounds(o)[1].z for o in things)))
    if len(moved) and moved.max() < 1e-4 * sizes.max():
        warnings.append("nothing moved: everything lay where it was already")
    return lines, warnings


def _some(names):
    return ", ".join(one_line(name) for name in names[:4]) + (" and {:d} more".format(len(names) - 4) if len(names) > 4 else "")


def _finer(obj, wanted, what):
    """Cloth bends only at its points: a plain sheet of four of them stays a board."""
    mesh = obj.data
    size = max(obj.dimensions)
    edges = [(mesh.vertices[a].co - mesh.vertices[b].co) for a, b in (e.vertices for e in mesh.edges)] if len(mesh.edges) < 200_000 else []
    scale = obj.matrix_world.to_scale()
    longest = max((Vector([v * s for v, s in zip(edge, scale)]).length for edge in edges), default=0)
    if longest <= size / wanted * 1.6:
        return ""
    import bmesh
    before = len(mesh.vertices)
    form = bmesh.new()
    form.from_mesh(mesh)
    for _ in range(9):
        long = [edge for edge in form.edges if Vector([v * s for v, s in zip(edge.verts[0].co - edge.verts[1].co, scale)]).length > size / wanted * 1.6]
        if not long or len(form.verts) > 60_000:
            break
        bmesh.ops.subdivide_edges(form, edges=long, cuts=1, use_grid_fill=True)
    form.to_mesh(mesh)
    form.free()
    mesh.update()
    return "{:s} got finer for this, {:d} -> {:d} points, so that it can {:s}".format(one_line(obj.name), before, len(mesh.vertices), what)


def _solid(still, thick):
    for obj in still:
        if not any(m.type == 'COLLISION' for m in obj.modifiers):
            obj.modifiers.new("Collision", 'COLLISION')
        settings = obj.collision
        settings.thickness_outer = max(min(thick, 0.02), 0.001)
        settings.cloth_friction = 8
        settings.damping = 0.4


_CLOTH = {  # Weight of a point, how stiff it is against pulling and bending, air.
    'COTTON': (0.3, 15, 0.5, 1.0), 'SILK': (0.15, 5, 0.05, 1.0), 'LEATHER': (0.4, 80, 150, 1.0), 'RUBBER': (3.0, 15, 25, 1.0)}
FABRICS = tuple(_CLOTH)
_WEIGHS = {'COTTON': 0.2, 'SILK': 0.07, 'LEATHER': 0.9, 'RUBBER': 1.2}  # Kilograms for a square metre.


def _pins(obj, how):
    points = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", points)
    into = np.array(obj.matrix_world)
    world = points.reshape(-1, 3) @ into[:3, :3].T + into[:3, 3]
    low, high = world.min(axis=0), world.max(axis=0)
    near = 0.012 * max(high - low)
    if how == 'CORNERS':
        flat = np.argsort(-(high - low))[:2]
        chosen = set()
        for a in (low, high):
            for b in (low, high):
                corner = np.array([a[flat[0]], b[flat[1]]])
                off = np.linalg.norm(world[:, flat] - corner, axis=1)
                chosen |= set(np.nonzero(off < off.min() + near)[0].tolist())
        return sorted(chosen)
    if how == 'TOP':
        if high[2] - low[2] < 0.05 * max(high - low):
            raise ToolError("{:s} lies flat, so it has no upper edge to hang from; pin CORNERS, LEFT or RIGHT".format(one_line(obj.name)))
        return np.nonzero(world[:, 2] > high[2] - near)[0].tolist()
    axis = 0 if high[0] - low[0] >= high[1] - low[1] else 1
    return np.nonzero(world[:, axis] < low[axis] + near if how == 'LEFT' else world[:, axis] > high[axis] - near)[0].tolist()


def _cloth(things, still, args, frames):
    said = []
    for obj in things:
        said.append(_finer(obj, 45 if args.get("detail", 2) <= 2 else 90, "fall in folds"))
        for modifier in [m for m in obj.modifiers if m.type in {'CLOTH', 'COLLISION'}]:
            obj.modifiers.remove(modifier)
        weight, pull, bend, air = _CLOTH[args.get("fabric", 'COTTON')]
        cloth = obj.modifiers.new("Cloth", 'CLOTH')
        thick = next((i for i, m in enumerate(obj.modifiers) if m.type in {'SOLIDIFY', 'SUBSURF', 'BEVEL'}), None)
        if thick is not None:
            obj.modifiers.move(len(obj.modifiers) - 1, thick)
        settings = cloth.settings
        settings.quality = 10
        settings.mass = weight
        settings.tension_stiffness = settings.compression_stiffness = settings.shear_stiffness = pull
        settings.bending_stiffness, settings.air_damping = bend, air
        size = max(obj.dimensions)
        cloth.collision_settings.collision_quality = 5
        cloth.collision_settings.distance_min = min(0.015, max(0.004 * size, 0.001))
        cloth.collision_settings.use_self_collision = True
        cloth.collision_settings.self_distance_min = min(0.01, max(0.003 * size, 0.001))
        if args.get("pin", 'NONE') != 'NONE':
            held = _pins(obj, args["pin"])
            group = obj.vertex_groups.get("Held") or obj.vertex_groups.new(name="Held")
            group.remove(range(len(obj.data.vertices)))
            group.add(held, 1.0, 'REPLACE')
            settings.vertex_group_mass = group.name
        cloth.point_cache.frame_start, cloth.point_cache.frame_end = int(frames[0]), int(frames[-1])
        obj[TAG] = 'CLOTH'
        obj.data.shade_smooth()
    _solid(still, 0.004 * max(max(obj.dimensions) for obj in things))
    return [line for line in said if line]


def _jelly(things, still, args, frames):
    """
    A soft body is made of springs, and how stiff they must be depends on how heavy and how fine it is. It is tried, and
    stiffened until it keeps its shape: numbers that look right give a pancake.
    """
    said = []
    for obj in things:
        said.append(_finer(obj, 10, "wobble"))
        for modifier in [m for m in obj.modifiers if m.type in {'SOFT_BODY', 'COLLISION', 'CLOTH'}]:
            obj.modifiers.remove(modifier)
        soft = obj.modifiers.new("Jelly", 'CLOTH')
        settings = soft.settings
        size = obj.dimensions
        settings.quality = 12
        # How it moves depends only on how stiff it is for its weight. With its real weight, a point of a small jelly would
        # weigh a gram, and the forces the engine is made for would be out of all proportion.
        settings.mass = 0.3
        settings.tension_stiffness = settings.compression_stiffness = 0.6
        settings.shear_stiffness, settings.bending_stiffness = 0.3, 0.06
        settings.use_internal_springs = True
        settings.internal_spring_max_length = 0
        settings.internal_tension_stiffness = settings.internal_compression_stiffness = 0.18
        settings.internal_tension_stiffness_max = settings.internal_compression_stiffness_max = 0.27
        settings.air_damping = 0.0
        soft.collision_settings.distance_min = min(0.015, max(0.01 * max(size), 0.001))
        soft.collision_settings.collision_quality = 4
        soft.point_cache.frame_start, soft.point_cache.frame_end = int(frames[0]), int(frames[-1])
        obj[TAG] = 'JELLY'
        obj.data.shade_smooth()
    _solid(still, 0.004 * max(max(obj.dimensions) for obj in things))
    return [line for line in said if line]


def _soft_run(things, frames):
    """Work out cloth and jelly, and return the points at the start, in the middle and at the end."""
    scene = bpy.context.scene
    shapes, heights = {obj.name: [] for obj in things}, {obj.name: [] for obj in things}
    marks = {int(frames[0]), int(frames[len(frames) // 2]), int(frames[-3]), int(frames[-1])}
    for obj in things:
        cache = next(m for m in obj.modifiers if m.type == 'CLOTH').point_cache
        if cache.is_baked:
            with bpy.context.temp_override(scene=scene, point_cache=cache):
                bpy.ops.ptcache.free_bake()
    for frame in frames:
        scene.frame_set(int(frame))
        for obj in things:
            points = _points(obj)
            heights[obj.name].append(float(np.ptp(points[:, 2])))
            if int(frame) in marks:
                shapes[obj.name].append((int(frame), points))
    for obj in things:
        cache = next(m for m in obj.modifiers if m.type == 'CLOTH').point_cache
        with bpy.context.temp_override(scene=scene, object=obj, active_object=obj, point_cache=cache):
            bpy.ops.ptcache.bake_from_cache()
    return shapes, heights


def _wind(args, things):
    if "wind" not in args:
        return ""
    speed = vector(args["wind"], "wind")
    if speed.length < 1e-6:
        return ""
    for obj in [o for o in bpy.context.scene.objects if o.get(TAG) == 'WIND']:
        bpy.data.objects.remove(obj)
    _as_command(things[0])
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.object.effector_add(type='WIND', location=sum((o.matrix_world.translation for o in things), Vector()) / len(things) - speed.normalized() * 5)
    blow = bpy.context.object
    blow.name = "Wind"
    blow[TAG] = 'WIND'
    blow.rotation_euler = speed.to_track_quat('Z', 'Y').to_euler()
    # What the air presses with against what the cloth weighs, as in the real world. The engine counts the wind by area
    # and the weight by points, so that a fine sheet would hang limp in a storm.
    pressing = 0.2 * speed.length ** 2
    strongest = 0.0
    for obj in things:
        settings = next(m for m in obj.modifiers if m.type == 'CLOTH').settings
        area = sum(p.area for p in obj.data.polygons) * max(obj.matrix_world.to_scale()) ** 2
        real = _WEIGHS.get(args.get("fabric", 'COTTON'), 0.2) * 9.81
        strongest = max(strongest, min(pressing / real, 6.0) * settings.mass * len(obj.data.vertices) * 9.81 / (0.02 * max(area, 1e-9)))
    blow.field.strength = strongest
    blow.field.flow, blow.field.noise = 0.0, strongest * 0.25
    return "a wind of {:.3g} m a second blows".format(speed.length)


def _tank(things, still, args, kind):
    """The box in which water, smoke or fire is worked out: as large as is needed, no larger, or it would never end."""
    low = Vector([min(motion._bounds(o)[0][i] for o in things) for i in range(3)])
    high = Vector([max(motion._bounds(o)[1][i] for o in things) for i in range(3)])
    size = max(high - low)
    if "inside" in args:
        box = find(args["inside"])
        a, b = motion._bounds(box)
        return a - (b - a) * 0.02, b + (b - a) * 0.02 + Vector((0, 0, (b - a).z * 0.3 if kind == 'WATER' else 0)), size
    if kind == 'WATER':
        # A floor is the bottom of the box: a thin plate in the water would leak. What stands on it is flowed around.
        floors = [o for o in still if _is_floor(o, low, high)]
        near = [motion._bounds(o) for o in still if o not in floors and max(motion._bounds(o)[1] - motion._bounds(o)[0]) < 12 * size]
        a = Vector([min([low[i] - 2.0 * size] + [n[0][i] for n in near]) for i in range(3)])
        b = Vector([max([high[i] + 2.0 * size] + [n[1][i] for n in near]) for i in range(3)])
        for o in floors:  # No further than the floor goes.
            c, d = motion._bounds(o)
            for i in range(2):
                a[i], b[i] = max(a[i], min(c[i], low[i])), min(b[i], max(d[i], high[i]))
        a.z = max([motion._bounds(o)[1].z for o in floors], default=min(low.z, 0.0))
        b.z = high.z + 0.3 * size
        return a, b, size
    aside, up = (1.4, 6) if kind == 'SMOKE' else (0.45, 2.2)
    return low - Vector((aside, aside, 0.05)) * size, high + Vector((aside, aside, up)) * size, size


def _is_floor(obj, low, high):
    a, b = motion._bounds(obj)
    return b.z < low.z + 0.02 * (high.z - low.z) and all(a[i] <= low[i] and b[i] >= high[i] for i in range(2)) and b.z - a.z < 0.35 * max(b.x - a.x, b.y - a.y)


def _cache_folder(name):
    """
    Where the engine writes what it works out. It is a new folder among the temporary files every time, so that nothing
    that was tried fills the folder of the project; ``keep`` takes what is in use along when the project is saved.
    """
    base = os.path.join(bpy.app.tempdir, "simulation")
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(prefix=_plain(name) + "_", dir=base)


def _plain(name):
    return "".join(c if c.isalnum() else "_" for c in name) or "_"


_OURS = {"config", "data", "guiding", "mesh", "noise", "particles", "script", "spray"}  # What the engine puts into such a folder.


@bpy.app.handlers.persistent
def keep(filepath="", *_unused):
    """Before a project is saved: water, smoke and fire that were worked out move into a folder next to it."""
    if not filepath:
        return
    filepath = os.path.abspath(filepath)
    from . import checkpoints
    from ..studio import film_job
    if os.path.normcase(os.path.dirname(filepath)) == os.path.normcase(os.path.abspath(checkpoints.folder())) \
            or os.path.basename(filepath) == film_job.SCENE:
        return  # A copy, not the project: the open one keeps its simulation where it has it.
    stem = _plain(os.path.splitext(os.path.basename(filepath))[0])
    for obj in bpy.data.objects:
        if obj.get(TAG) not in {'WATER', 'SMOKE', 'FIRE'} or obj.library is not None:
            continue
        domain = next((m.domain_settings for m in obj.modifiers if m.type == 'FLUID' and m.fluid_type == 'DOMAIN'), None)
        if domain is None:
            continue
        source = os.path.normpath(bpy.path.abspath(domain.cache_directory))
        target = os.path.join(os.path.dirname(filepath), "simulation", stem + "_" + _plain(obj.name))
        if os.path.normcase(source) == os.path.normcase(target) or not os.path.isdir(source):
            continue
        try:
            if os.path.isdir(target):
                if not set(os.listdir(target)) <= _OURS:
                    target = tempfile.mkdtemp(prefix=os.path.basename(target) + "_", dir=os.path.dirname(target))  # Somebody else's.
                else:
                    shutil.rmtree(target)
            shutil.copytree(source, target, dirs_exist_ok=True)
        except OSError as error:
            print("aratasi: the simulation of {:s} could not be kept next to the project: {!s}".format(obj.name, error))
            continue
        # Counted from where the project is now; saving it somewhere else counts it anew.
        domain.cache_directory = bpy.path.relpath(target) if bpy.data.filepath and _same_drive(target, bpy.data.filepath) else target


def _same_drive(one, other):
    return os.path.splitdrive(one)[0].lower() == os.path.splitdrive(other)[0].lower()


def _fluid(things, still, args, frames, kind):
    scene = bpy.context.scene
    low, high, size = _tank(things, still, args, kind)
    detail = {1: 40, 2: 72, 3: 120}[min(max(int(args.get("detail", 2)), 1), 3)]
    if kind == 'WATER' and "inside" not in args:
        low.z -= 1.6 * max(high - low) / detail  # The lowest cells are the wall of the box, on which the water would hover.
    span = high - low
    title = {"WATER": "Water", "SMOKE": "Smoke", "FIRE": "Fire"}[kind]
    for old in [o for o in scene.objects if o.get(TAG) in {'WATER', 'SMOKE', 'FIRE'} and set(o.get(_FROM, "").split("\n")) & {t.name for t in things}]:
        bpy.data.objects.remove(old)  # Worked out before, from the same things.
    bpy.context.view_layer.update()
    mesh = bpy.data.meshes.new(title)
    corners = [(x, y, z) for z in (low.z, high.z) for y in (low.y, high.y) for x in (low.x, high.x)]
    middle = (low + high) / 2
    mesh.from_pydata([tuple(Vector(c) - middle) for c in corners], [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    tank = bpy.data.objects.new(title, mesh)
    tank.location = middle
    scene.collection.objects.link(tank)
    tank[TAG], tank[_FROM] = kind, "\n".join(obj.name for obj in things)
    if kind != 'WATER':
        tank.display_type = 'WIRE'
    _as_command(tank)
    fluid = tank.modifiers.new("Fluid", 'FLUID')
    fluid.fluid_type = 'DOMAIN'
    domain = fluid.domain_settings
    domain.domain_type = 'LIQUID' if kind == 'WATER' else 'GAS'
    domain.resolution_max = detail
    domain.cache_type = 'ALL'
    domain.cache_directory = _cache_folder(tank.name)
    domain.cache_frame_start, domain.cache_frame_end = int(frames[0]), int(frames[-1])
    if kind == 'WATER':
        domain.use_mesh = True
        domain.mesh_particle_radius = 1.6
        domain.use_fractions = True
        domain.use_flip_particles = True
        for side in ("front", "back", "left", "right"):  # Without a vessel it runs away over the edge, and does not climb a wall that nobody sees.
            setattr(domain, "use_collision_border_" + side, "inside" in args)
        domain.use_collision_border_bottom = True
        domain.use_collision_border_top = False
    else:
        for side in ("front", "back", "left", "right", "top"):
            setattr(domain, "use_collision_border_" + side, False)
        domain.use_collision_border_bottom = True
        domain.use_noise = detail > 72
        domain.vorticity = 0.15
        domain.use_dissolve_smoke = True
        domain.dissolve_speed = 60 if kind == 'SMOKE' else 25
    for obj in things:
        for modifier in [m for m in obj.modifiers if m.type == 'FLUID']:
            obj.modifiers.remove(modifier)
        flow = obj.modifiers.new("Fluid", 'FLUID')
        flow.fluid_type = 'FLOW'
        settings = flow.flow_settings
        settings.flow_type = {'WATER': 'LIQUID', 'SMOKE': 'SMOKE', 'FIRE': 'BOTH'}[kind]
        settings.flow_behavior = 'INFLOW' if kind != 'WATER' or args.get("flows") else 'GEOMETRY'
        if kind != 'WATER':
            settings.density, settings.temperature = 1.0, 1.0 if kind == 'SMOKE' else 2.0
            settings.fuel_amount = 1.2
            settings.surface_distance = 0.5 if kind == 'SMOKE' else 1.0
        if "push" in args:
            settings.use_initial_velocity = True
            settings.velocity_coord = args["push"]
        obj[TAG] = kind + " source"
        if kind == 'WATER' or args.get("hide_source"):
            obj.hide_render = True
            obj.display_type = 'WIRE'
    under = Vector([min(motion._bounds(o)[0][i] for o in things) for i in range(3)]), Vector([max(motion._bounds(o)[1][i] for o in things) for i in range(3)])
    floors = [obj for obj in still if _is_floor(obj, *under)]
    for obj in still:
        a, b = motion._bounds(obj)
        if any(b[i] < low[i] + 1e-6 or a[i] > high[i] for i in range(3)) or kind == 'WATER' and obj in floors:
            continue
        hit = next((m for m in obj.modifiers if m.type == 'FLUID'), None) or obj.modifiers.new("Fluid", 'FLUID')
        hit.fluid_type = 'EFFECTOR'
        thin = min(b - a) < 2.5 * max(span) / detail
        hit.effector_settings.use_plane_init = not _closed(obj)
        hit.effector_settings.surface_distance = 0.6 if thin else 0.0
    _look_of(tank, kind, min(min((under[1] - under[0])[:2]), size))
    bpy.context.view_layer.update()
    _as_command(tank)
    with bpy.context.temp_override(object=tank, active_object=tank, selected_objects=[tank]):
        done = bpy.ops.fluid.bake_all()
    if 'FINISHED' not in done:
        raise ToolError("the {:s} could not be worked out; is the disk full?".format(kind.lower()))
    return tank, max(span) / detail, span


def _closed(obj):
    count = {}
    if len(obj.data.polygons) > 200_000:
        return True
    for polygon in obj.data.polygons:
        for key in polygon.edge_keys:
            count[key] = count.get(key, 0) + 1
    return bool(count) and all(value == 2 for value in count.values())


def _look_of(tank, kind, thick):
    name = {"WATER": "Water", "SMOKE": "Smoke", "FIRE": "Fire"}[kind]
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    if kind == 'WATER':
        shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
        for key, value in (("Base Color", (0.45, 0.72, 0.8, 1)), ("Roughness", 0.02), ("IOR", 1.333), ("Transmission Weight", 0.8)):
            shader.inputs[key].default_value = value
        materials.see_through(material)
        tank.data.shade_smooth()
    else:
        tree.nodes.clear()
        volume = tree.nodes.new("ShaderNodeVolumePrincipled")
        output = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(volume.outputs[0], output.inputs["Volume"])
        volume.inputs["Color"].default_value = (0.55, 0.55, 0.57, 1) if kind == 'SMOKE' else (0.08, 0.08, 0.08, 1)
        volume.inputs["Density"].default_value = 6.0 / max(max(tank.dimensions), 0.05)
        if kind == 'FIRE':
            info = tree.nodes.new("ShaderNodeAttribute")
            info.attribute_name = "flame"
            ramp = tree.nodes.new("ShaderNodeValToRGB")
            ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[0].position = (0, 0, 0, 1), 0.05
            ramp.color_ramp.elements[1].color, ramp.color_ramp.elements[1].position = (1.0, 0.42, 0.06, 1), 0.9
            middle = ramp.color_ramp.elements.new(0.4)
            middle.color = (0.9, 0.09, 0.005, 1)
            strong = tree.nodes.new("ShaderNodeMath")
            strong.operation = 'MULTIPLY'
            strong.inputs[1].default_value = 1.1 / max(thick, 1e-3)  # The light adds up over the depth of the flames.
            tree.links.new(info.outputs["Fac"], ramp.inputs[0])
            tree.links.new(info.outputs["Fac"], strong.inputs[0])
            tree.links.new(ramp.outputs[0], volume.inputs["Emission Color"])
            tree.links.new(strong.outputs[0], volume.inputs["Emission Strength"])
    tank.data.materials.append(material)


def _volume_of(points_mesh):
    """How much a closed shape holds."""
    seen = points_mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = seen.to_mesh()
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    if not count:
        seen.to_mesh_clear()
        return 0.0, None
    corners = np.empty(count * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    into = np.array(points_mesh.matrix_world)
    points = points.reshape(-1, 3).astype(float) @ into[:3, :3].T + into[:3, 3]
    seen.to_mesh_clear()
    a, b, c = (points[corners.reshape(-1, 3)[:, i]] for i in range(3))
    return abs(float((a * np.cross(b, c)).sum() / 6)), points


def _drops(name, kind, area, fall, drift, speed, many, size, still, material):
    """
    Drops or flakes whose places follow from the time alone: every frame is right at once, without working out the ones
    before it, and nothing has to be stored. Each falls along its own line, over and over, and ends where that line meets
    something.
    """
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.is_modifier = True
    tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    link = tree.links.new

    def node(kind_, inputs=(), **settings):
        made = tree.nodes.new(kind_)
        for key, value in settings.items():
            setattr(made, key, value)
        for index, value in inputs:
            if isinstance(value, bpy.types.NodeSocket):
                link(value, made.inputs[index])
            else:
                made.inputs[index].default_value = value
        return made

    def math_(operation, one, other):
        return node('ShaderNodeMath', ((0, one), (1, other)), operation=operation).outputs[0]
    chance = [node('FunctionNodeRandomValue', (("Seed", seed),), data_type='FLOAT') for seed in range(4)]
    by = [made.outputs["Value"] if made.outputs["Value"].enabled else next(s for s in made.outputs if s.enabled) for made in chance]
    start = node('ShaderNodeCombineXYZ', ((0, math_('MULTIPLY', math_('SUBTRACT', by[0], 0.5), area[0])),
                                          (1, math_('MULTIPLY', math_('SUBTRACT', by[1], 0.5), area[1])))).outputs[0]
    way = Vector((drift[0], drift[1], -fall))
    time = node('GeometryNodeInputSceneTime').outputs["Seconds"]
    quick = math_('ADD', math_('MULTIPLY', by[3], 0.3), 0.85)  # Not all equally fast.
    share = math_('FRACT', math_('ADD', by[2], math_('MULTIPLY', math_('MULTIPLY', time, quick), speed / fall)), 0.0)
    along_ = node('ShaderNodeVectorMath', ((0, tuple(way)),), operation='SCALE')
    link(share, along_.inputs["Scale"])
    place = node('ShaderNodeVectorMath', ((0, start), (1, along_.outputs[0])), operation='ADD').outputs[0]
    if kind == 'SNOW':  # Flakes sway.
        turn = math_('ADD', math_('MULTIPLY', time, 1.7), math_('MULTIPLY', by[3], 40.0))
        sway = node('ShaderNodeCombineXYZ', ((0, math_('MULTIPLY', math_('SINE', turn, 0.0), 0.12)),
                                             (1, math_('MULTIPLY', math_('COSINE', math_('MULTIPLY', turn, 0.8), 0.0), 0.12)))).outputs[0]
        place = node('ShaderNodeVectorMath', ((0, place), (1, sway)), operation='ADD').outputs[0]
    points = node('GeometryNodePoints', ((0, many), (1, place))).outputs[0]
    ball = node('GeometryNodeMeshIcoSphere', ((0, size), (1, 1))).outputs["Mesh"]
    turned = None
    if kind == 'RAIN':
        long_ = node('GeometryNodeTransform', (("Geometry", ball), ("Scale", (1, 1, max(speed / 90 / size / 2, 1.0))))).outputs[0]  # Drawn out by its speed.
        ball = long_
        turned = node('FunctionNodeAlignRotationToVector', (("Vector", tuple(way)),), axis='Z').outputs[0]
    ball = node('GeometryNodeSetMaterial', (("Geometry", ball), ("Material", material))).outputs[0]
    put = node('GeometryNodeInstanceOnPoints', (("Points", points), ("Instance", ball)))
    if turned is not None:
        link(turned, put.inputs["Rotation"])
    if still:
        joined = node('GeometryNodeJoinGeometry')
        for obj in still:
            info = node('GeometryNodeObjectInfo', (("Object", obj),), transform_space='RELATIVE')
            link(info.outputs["Geometry"], joined.inputs[0])
        ray = node('GeometryNodeRaycast', (("Target Geometry", joined.outputs[0]), ("Source Position", start), ("Ray Direction", tuple(way.normalized())),
                                           ("Ray Length", way.length * 1.01)))
        gone = math_('MULTIPLY', share, way.length)
        before = node('ShaderNodeMath', ((0, gone), (1, ray.outputs["Hit Distance"])), operation='LESS_THAN').outputs[0]
        free = node('FunctionNodeBooleanMath', ((0, ray.outputs["Is Hit"]),), operation='NOT').outputs[0]
        seen = node('FunctionNodeBooleanMath', ((0, before), (1, free)), operation='OR').outputs[0]
        link(seen, put.inputs["Selection"])
    end = node('NodeGroupOutput')
    link(put.outputs[0], end.inputs[0])
    return tree


def _weather(kind, args):
    """Rain or snow over a place, as many single drops or flakes, that end where they land."""
    scene = bpy.context.scene
    for obj in [o for o in scene.objects if o.get(TAG) == kind]:
        bpy.data.objects.remove(obj)
    bpy.context.view_layer.update()
    middle, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
    still = [o for o in scene.objects if o.type == 'MESH' and TAG_AROUND not in o and o.visible_get() and len(o.data.polygons) and len(o.data.vertices) < 300_000]
    boxes = {o.name: motion._bounds(o) for o in still}
    if "at" in args:
        middle = vector(args["at"], "at")
    across = max([max(max(abs(b[i] - middle[i]), abs(a[i] - middle[i])) for i in range(2)) * 2 for a, b in boxes.values()], default=0)
    wide = args.get("width") or max(min(across, 40.0), min(max(radius * 2.4, 4.0), 40.0))
    if not 0.05 <= wide <= 2000:
        raise ToolError("width has to be from 0.05 to 2000 metres")
    bottom = min([a.z for a, b in boxes.values()], default=0.0)
    top = max(max([b.z for a, b in boxes.values()], default=0.0) + 0.15 * wide, bottom + 0.5 * wide)
    rain = kind == 'RAIN'
    speed = 8.0 if rain else 1.2
    fall = top - bottom
    wind = vector(args["wind"], "wind") if "wind" in args else Vector((0, 0, 0))
    drift = wind.x * fall / speed, wind.y * fall / speed
    # It comes from where the wind comes from, so that it lands on the whole place and not beside it.
    area = wide + abs(drift[0]), wide + abs(drift[1])
    strong = args.get("strength", 50) / 100
    if not 0 < strong <= 1:
        raise ToolError("strength is a percentage, from 1 to 100")
    wished = (40 if rain else 60) * strong * area[0] * area[1] * fall
    many = int(max(min(wished, 60_000), 200))
    bigger = min(max((wished / many) ** 0.34, 1.0), 3.5)  # Fewer, but larger ones over a wide place.
    material = bpy.data.materials.new("Drops" if rain else "Flakes")
    material.use_nodes = True
    shader = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value = (0.8, 0.88, 0.95, 1) if rain else (0.95, 0.96, 1.0, 1)
    shader.inputs["Roughness"].default_value = 0.1 if rain else 0.7
    still.sort(key=lambda o: -(boxes[o.name][1] - boxes[o.name][0]).length)
    title = kind.title()
    cloud = bpy.data.objects.new(title, bpy.data.meshes.new(title))
    cloud.location = (middle.x - drift[0] / 2, middle.y - drift[1] / 2, top)
    cloud[TAG], cloud[TAG_AROUND] = kind, True
    scene.collection.objects.link(cloud)
    cloud.modifiers.new(title, 'NODES').node_group = _drops(title, kind, area, fall, drift, speed, many, (0.0012 if rain else 0.004) * bigger, still[:60], material)
    bpy.context.view_layer.update()
    seen = sum(1 for i in bpy.context.evaluated_depsgraph_get().object_instances if i.is_instance and i.parent and i.parent.original == cloud)
    return middle, many, wide, seen


def simulate(args):
    """The tool ``simulate``."""
    kind = args["kind"]
    scene = bpy.context.scene
    seconds = args.get("seconds") or {'FALL': 4, 'CLOTH': 3, 'JELLY': 3, 'WATER': 3, 'SMOKE': 4, 'FIRE': 3}.get(kind, 1)
    if not 0.2 <= seconds <= 60:
        raise ToolError("seconds has to be from 0.2 to 60")
    for key, low, high in (("weight", 1e-6, 1e7), ("bounce", 0, 1), ("friction", 0, 1)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    stages.set_mode('OBJECT')
    if kind in {'RAIN', 'SNOW'}:
        middle, many, wide, alive = _weather(kind, args)
        return "{:s} falls over {:.3g} by {:.3g} m around {!s}, {:d} {:s}, {:d} of them in the air now and the others under a roof or landed; it falls all the time, at every frame.{:s}".format(
            "rain" if kind == 'RAIN' else "snow", wide, wide, rounded(middle)[:2], many, "drops" if kind == 'RAIN' else "flakes", alive,
            "" if alive else " WARNING: nothing is in the air; tell the person it did not work.")
    if not args.get("names"):
        raise ToolError("say in names what {:s}".format({'FALL': "falls", 'CLOTH': "is cloth", 'JELLY': "is soft"}.get(kind, "the {:s} comes from".format(kind.lower()))))
    if kind in {'SMOKE', 'FIRE'} and ("wind" in args or "width" in args):
        raise ToolError("simulate has no wind or width for {:s}: it rises straight up in a box about seven times as high as its source. {:s}".format(
            kind.lower(), "effect SMOKE has both, and needs no working out" if kind == 'SMOKE' else "Leave them out"))
    things = _meshes(args["names"], "do that")
    if any("aratasi_landmarks" in obj for obj in things) and kind in {'FALL', 'CLOTH', 'JELLY'}:
        raise ToolError("a person does not {:s} like a thing; use act".format(kind.lower()))
    first = int(args.get("first_frame", scene.frame_start))
    frames = np.arange(first, first + max(round(seconds * _rate()), 3) + 1)
    others = any(o.animation_data and o.animation_data.action for o in scene.objects if o.name not in (args.get("names") or ()))
    scene.frame_start = min(scene.frame_start, first)
    scene.frame_end = max(int(frames[-1]), scene.frame_end if others else 0)
    scene.frame_set(first)
    bpy.context.view_layer.update()
    still = _still(things, args)
    said = []
    if kind in {'FALL', 'CLOTH', 'JELLY'} and not _below(things, still) and not (kind == 'CLOTH' and args.get("pin", 'NONE') != 'NONE'):
        floor = _floor(things)
        still.append(floor)
        said.append("there was nothing below to land on, so there is a ground at z {:.4g} now".format(motion._bounds(floor)[1].z))
    sizes = [max(motion._bounds(o)[1] - motion._bounds(o)[0]) for o in things]
    warnings = []
    if kind == 'FALL':
        told = _fall(things, still, args, frames)
        lines, warnings = _fallen(things, still, frames, sizes, _pushed(things, args) if "push" in args else ())
        lines.append(told)
    elif kind in {'CLOTH', 'JELLY'}:
        said += (_cloth if kind == 'CLOTH' else _jelly)(things, still, args, frames)
        wind = _wind(args, things)
        said += [wind] if wind else []
        starts = {obj.name: _points(obj) for obj in things}
        lines = []
        bounds = {}  # The firmest that was too soft and the softest that was too firm.
        for attempt in range(7):
            shapes, heights = _soft_run(things, frames)
            again = []
            for obj in things if kind == 'JELLY' else ():
                settings = next(m for m in obj.modifiers if m.type == 'CLOTH').settings
                now = settings.tension_stiffness
                soft, firm = bounds.get(obj.name, (None, None))
                kept = float(np.mean(heights[obj.name][-5:])) / max(np.ptp(starts[obj.name][:, 2]), 1e-9)
                if not np.isfinite(kept) or kept < 0.85:
                    soft = now
                elif kept > 0.95 and now > 0.005:
                    firm = now
                else:
                    continue
                bounds[obj.name] = soft, firm
                again.append((settings, math.sqrt(soft * firm) / now if soft and firm else 5.0 if soft else 0.2))
            if not again or attempt == 6:
                break
            for settings, factor in again:
                for key in ("tension_stiffness", "compression_stiffness", "shear_stiffness", "internal_tension_stiffness", "internal_compression_stiffness",
                            "bending_stiffness"):
                    setattr(settings, key, getattr(settings, key) * factor)
                settings.internal_tension_stiffness_max = settings.internal_tension_stiffness * 1.5
                settings.internal_compression_stiffness_max = settings.internal_compression_stiffness * 1.5
        for obj, size in zip(things, sizes):
            end, before = shapes[obj.name][-1][1], shapes[obj.name][-2][1]
            begun = starts[obj.name]
            if not np.isfinite(end).all() or np.ptp(end, axis=0).max() > 20 * size:
                warnings.append("{:s} burst apart. Leave a gap between it and what it falls on, and give it less push".format(one_line(obj.name)))
                continue
            speed = float(np.linalg.norm(end - before, axis=1).mean()) * _rate() / 2
            low, high = end.min(axis=0), end.max(axis=0)
            lines.append("{:s}: from z {:.4g} to {:.4g}, {:.4g} by {:.4g} m wide{:s}".format(
                one_line(obj.name), low[2], high[2], high[0] - low[0], high[1] - low[1],
                ", its points moved {:.3g} m on average".format(float(np.linalg.norm(end - begun, axis=1).mean()))))
            if kind == 'JELLY':
                kept = np.ptp(end[:, 2]) / max(np.ptp(begun[:, 2]), 1e-9)
                lines[-1] += ", {:.0f} % of its height, squeezed to {:.0f} % when it lands".format(
                    100 * kept, 100 * min(heights[obj.name]) / max(np.ptp(begun[:, 2]), 1e-9))
                if kept < 0.6:
                    warnings.append("{:s} collapsed to {:.0f} % of its height; a closed shape without thin parts holds better".format(one_line(obj.name), 100 * kept))
            if speed > 0.15 * max(size, 0.2) and "wind" not in args:
                warnings.append("{:s} still moves at the last frame; give more seconds".format(one_line(obj.name)))
            bottom = min((motion._bounds(o)[0].z for o in still), default=None)
            if bottom is not None and float(np.median(end[:, 2])) < bottom - 0.05 * size and args.get("pin", 'NONE') == 'NONE':
                warnings.append("{:s} passed through what is below it; make that thicker, or put it on a closed shape".format(one_line(obj.name)))
    else:
        tank, cell, span = _fluid(things, still, args, frames, kind)
        lines = ["{:s} is worked out in a box of {!s} m, in cells of {:.3g} m".format(one_line(tank.name), rounded(span), cell)]
        if kind == 'WATER':
            scene.frame_set(int(frames[0]) + 1)
            begun, _p = _volume_of(tank)
            scene.frame_set(int(frames[-1]))
            now, points = _volume_of(tank)
            if points is None or not now:
                warnings.append("no water is left at the end. It ran out of the box, or its source is thinner than two cells; give a larger source or detail 3")
            else:
                low, high = points.min(axis=0), points.max(axis=0)
                lines.append("at the end the water goes from z {:.4g} to {:.4g}, {:.4g} by {:.4g} m wide, {:.0f} % of what it was".format(
                    low[2], high[2], high[0] - low[0], high[1] - low[1], 100 * now / max(begun, 1e-12)))
                if begun and now > 1.4 * begun and not args.get("flows"):
                    lines.append("it looks like more because a thin layer is drawn at least two cells thick; detail 3 is truer")
                if begun and now < 0.6 * begun and not args.get("flows"):
                    warnings.append("only {:.0f} % of the water is left{:s}".format(100 * now / begun, "; detail 3 loses less" if "inside" in args else
                                    ", the rest ran out over the edge. inside names a vessel that keeps it"))
        else:
            scene.frame_set(int(frames[-1]))
            seen = tank.evaluated_get(bpy.context.evaluated_depsgraph_get())
            grid = np.array(next(m for m in seen.modifiers if m.type == 'FLUID').domain_settings.density_grid[:])
            filled = float((grid > 0.02).mean()) if len(grid) else 0.0
            lines.append("at the end {:s} fills {:.0f} % of it".format(kind.lower(), 100 * filled))
            if filled < 0.005:
                warnings.append("there is nearly no {:s}; give a larger source".format(kind.lower()))
        thin = [obj.name for obj in things if min(motion._bounds(obj)[1] - motion._bounds(obj)[0]) < 2 * cell]
        if thin:
            warnings.append("{:s} is thinner than two cells of {:.3g} m, so little comes from it; make it thicker or use detail 3".format(_some(thin), cell))
    scene.frame_set(scene.frame_start)
    bpy.context.view_layer.update()
    text = "worked out {:s} for {:.3g} s, frames {:d} to {:d}:\n- ".format(kind.lower(), seconds, int(frames[0]), int(frames[-1])) + "\n- ".join(lines or ["nothing to tell"])
    if said:
        text += "\n" + "; ".join(said) + "."
    if warnings:
        text += "\nWARNING: " + ". ".join(warnings) + "."
    return text
