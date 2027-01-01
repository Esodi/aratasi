# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Pointing at a place instead of guessing its numbers.

Every picture of ``look`` is remembered with how it was taken. A spot, a line or an outline given on it, as shares of the picture,
is followed back into the scene and lands exactly on the surface that was seen there. What lies under it becomes a named part of the
object, which every tool that takes ``part`` can work on, and the answer is a close picture with that part in red, so that the one
who pointed sees whether it is on what was meant before anything is changed.

The person can do the same in the window (see :mod:`spot`), and a figure has places of its own that are asked for by name.
"""

import math

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .. import project, stages
from . import skeleton
from .base import ToolError, find, one_line

SHAPES = ('SPOT', 'LINE', 'OUTLINE')
_KEPT = 60
_shots = {}  # Number of a picture: how it was taken.
_count = [0]


# -----------------------------------------------------------------------------
# What a picture saw

def remember(camera, width, height):
    """Note how a picture is about to be taken. Returns its number."""
    scene = bpy.context.scene
    render = scene.render
    before = render.resolution_x, render.resolution_y
    render.resolution_x, render.resolution_y = width, height
    try:
        bpy.context.view_layer.update()
        corners = [Vector(c) for c in camera.data.view_frame(scene=scene)]
    finally:
        render.resolution_x, render.resolution_y = before
    _count[0] += 1
    _shots[_count[0]] = {
        "matrix": camera.matrix_world.copy(), "corners": corners, "perspective": camera.data.type != 'ORTHO', "size": (width, height),
        "scene": scene.name,
    }
    for old in sorted(_shots)[:-_KEPT]:
        del _shots[old]
    return _count[0]


def forget():
    _shots.clear()


def _shot(number):
    if number is None:
        if not _shots:
            raise ToolError("there is no picture to point at yet: take one with look, with rulers true")
        return _shots[max(_shots)]
    if number not in _shots:
        raise ToolError("there is no picture {!s}; the latest is {!s}".format(number, max(_shots, default="none")))
    return _shots[number]


def _edges(shot):
    """``(left, right, top, bottom, depth)`` of the picture, as the camera has it."""
    corners = shot["corners"]
    return (min(c.x for c in corners), max(c.x for c in corners), max(c.y for c in corners), min(c.y for c in corners), corners[0].z)


def _ray(shot, u, v):
    """The line of sight through the place ``u`` from the left, ``v`` from the top, in the world."""
    if shot.get("window"):  # The person's own view, see spot.py.
        inverse = shot["project"].inverted()
        near, far = (inverse @ Vector((u * 2 - 1, 1 - v * 2, depth, 1.0)) for depth in (-1.0, 1.0))
        near, far = near.xyz / near.w, far.xyz / far.w
        return near, (far - near).normalized()
    left, right, top, bottom, depth = _edges(shot)
    point = Vector((left + (right - left) * u, top + (bottom - top) * v, depth))
    matrix = shot["matrix"]
    if shot["perspective"]:
        origin = matrix.translation.copy()
        return origin, (matrix @ point - origin).normalized()
    direction = -(matrix.to_3x3() @ Vector((0, 0, 1))).normalized()
    return matrix @ Vector((point.x, point.y, 0)), direction


def shares(shot, places):
    """Where places of the world are in a picture: rows of ``(u, v, depth)``."""
    if shot.get("window"):
        clip = np.column_stack((places, np.ones(len(places)))) @ np.array(shot["project"]).T
        deep = np.maximum(clip[:, 3], 1e-9)
        view = np.array(shot["view"])
        return np.column_stack(((clip[:, 0] / deep + 1) / 2, 1 - (clip[:, 1] / deep + 1) / 2, -(places @ view[2, :3] + view[2, 3])))
    inverse = np.array(shot["matrix"].inverted())
    local = places @ inverse[:3, :3].T + inverse[:3, 3]
    left, right, top, bottom, depth = _edges(shot)
    x, y = local[:, 0], local[:, 1]
    if shot["perspective"]:
        deep = np.maximum(-local[:, 2], 1e-6)
        x, y = x * (-depth) / deep, y * (-depth) / deep
    return np.column_stack(((x - left) / (right - left), (y - top) / (bottom - top), -local[:, 2]))


# -----------------------------------------------------------------------------
# The shape as it is seen

def shape(obj):
    """``(points, normals)`` of a mesh in the world, as it is seen now, in the order of its own points."""
    if obj.type != 'MESH':
        raise ToolError("{:s} is not a mesh".format(one_line(obj.name)))
    mesh, matrix = obj.data, np.array(obj.matrix_world)
    count = len(mesh.vertices)
    if not count:
        raise ToolError("{:s} has no points".format(one_line(obj.name)))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    shown = obj.evaluated_get(depsgraph)
    seen = shown.data if len(shown.data.vertices) == count else mesh
    points, normals = np.empty(count * 3, np.float32), np.empty(count * 3, np.float32)
    seen.vertices.foreach_get("co", points)
    seen.vertex_normals.foreach_get("vector", normals)
    points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    normals = normals.reshape(-1, 3) @ np.linalg.inv(matrix[:3, :3])
    return points, normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


def hit(shot, u, v, only):
    """The first surface seen there: ``(place, object)``, or None."""
    origin, direction = _ray(shot, u, v)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    if only is None:
        start = origin
        for _ in range(8):
            found, place, _normal, _index, thing, _matrix = bpy.context.scene.ray_cast(depsgraph, start, direction)
            if not found:
                return None
            thing = thing.original
            if thing.type == 'MESH' and (shot.get("window") or not thing.hide_render):
                return place.copy(), thing
            start = place + direction * 1e-4
        return None
    shown = only.evaluated_get(depsgraph)
    inverse = only.matrix_world.inverted()
    found, place, _normal, _index = shown.ray_cast(inverse @ origin, (inverse.to_3x3() @ direction).normalized())
    return (only.matrix_world @ place, only) if found else None


def _along(points, path):
    """How far each point is from the line through ``path``."""
    best = np.linalg.norm(points - path[0], axis=1)
    for a, b in zip(path[:-1], path[1:]):
        way = b - a
        length = float(way @ way)
        if length < 1e-12:
            continue
        share = np.clip((points - a) @ way / length, 0.0, 1.0)
        best = np.minimum(best, np.linalg.norm(points - (a + share[:, None] * way), axis=1))
    return best


def _inside(flat, outline):
    """Which of the places in a picture lie inside the closed outline."""
    x, y = flat[:, 0], flat[:, 1]
    found = np.zeros(len(flat), bool)
    for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
        crosses = (ay > y) != (by > y)
        with np.errstate(divide='ignore', invalid='ignore'):
            at = ax + (y - ay) * (bx - ax) / (by - ay if by != ay else 1e-12)
        found ^= crosses & (x < at)
    return found


def _joined(obj, chosen, seeds):
    """Of the chosen points those that hang together with one of the seeds: not what lies behind, or the other lip."""
    mesh = obj.data
    edges = np.empty(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    edges = edges[chosen[edges[:, 0]] & chosen[edges[:, 1]]]
    reached = np.zeros(len(chosen), bool)
    reached[seeds] = True
    while True:
        more = reached.copy()
        more[edges[:, 1][reached[edges[:, 0]]]] = True
        more[edges[:, 0][reached[edges[:, 1]]]] = True
        if more.sum() == reached.sum():
            return reached & chosen
        reached = more


def _mirrored(obj, points):
    matrix = np.array(obj.matrix_world)
    across, origin = matrix[:3, 0] / np.linalg.norm(matrix[:3, 0]), matrix[:3, 3]
    return points - 2 * ((points - origin) @ across)[:, None] * across


def under(obj, path, width, mirror=False):
    """
    The points of the object under a line that lies on it, ``width`` metres wide. ``path`` is places in the world; one is a spot.
    """
    points, _normals = shape(obj)
    path = np.array(path, float)
    paths = [path, _mirrored(obj, path)] if mirror else [path]
    chosen = np.zeros(len(points), bool)
    for one in paths:
        near = _along(points, one) <= width / 2
        seeds = [int(np.linalg.norm(points - place, axis=1).argmin()) for place in one]
        near[seeds] = True
        chosen |= _joined(obj, near, seeds)
    return chosen


def name_part(obj, chosen, name):
    """Make the chosen points the part of that name, in place of an earlier one."""
    stages.set_mode('OBJECT')
    old = obj.vertex_groups.get(name)
    if old is not None:
        obj.vertex_groups.remove(old)
    group = obj.vertex_groups.new(name=name)
    group.add(np.flatnonzero(chosen).tolist(), 1.0, 'REPLACE')
    return group


def next_name(obj, word="mark"):
    number = 1
    while obj.vertex_groups.get("{:s} {:d}".format(word, number)) is not None:
        number += 1
    return "{:s} {:d}".format(word, number)


# -----------------------------------------------------------------------------
# Places of a figure that are asked for by name

def _between(a, b, share, out=(0.0, 0.0, 0.0)):
    return a + (b - a) * share + np.array(out)


def places():
    return ('NOSE_FOLDS', 'MOUTH_LINES', 'FOREHEAD_LINES', 'FROWN_LINES', 'UNDER_EYES', 'CROWS_FEET', 'NECK_LINES')


def _paths(figure, place):
    """The lines of a named place of a figure, on its left side (x above 0), in its own directions and metres."""
    marks = {key: np.array(value) for key, value in figure[skeleton.LANDMARKS].items()}
    unit = figure.get("aratasi_scale", 1.0)
    nose, corner, eye, chin = marks["tip of the nose"], marks["corner of the mouth"], marks["eye"], marks["chin"]
    if place == 'NOSE_FOLDS':
        top = np.array((0.019, nose[1] + 0.012, nose[2] + 0.002)) * (1, 1, 1)
        return [[top, _between(top, corner, 0.5, (0.010 * unit, 0.0, 0.0)), corner + (0.008 * unit, 0.002, -0.004 * unit)]], 0.016, True
    if place == 'MOUTH_LINES':
        return [[corner + (0.002 * unit, 0.0, -0.003 * unit), _between(corner, chin, 0.55, (0.022 * unit, 0.0, 0.0)), np.array((0.030 * unit, chin[1] + 0.012, chin[2] - 0.006 * unit))]], 0.012, True
    if place == 'FOREHEAD_LINES':
        brow = marks["middle of the brow"][2]
        high = [brow + step * unit for step in (0.017, 0.029, 0.041)]
        return [[np.array((x * unit, -0.1, z)) for x in (-0.045, -0.02, 0.0, 0.02, 0.045)] for z in high], 0.012, False
    if place == 'FROWN_LINES':
        brow = marks["middle of the brow"][2]
        return [[np.array((0.008 * unit, -0.1, brow + step * unit)) for step in (-0.006, 0.006, 0.020)]], 0.009, True
    if place == 'UNDER_EYES':
        return [[eye * (1, 1, 1) + np.array((x * unit, -0.012, -0.017 * unit)) for x in (-0.012, 0.0, 0.012)]], 0.010, True
    if place == 'CROWS_FEET':
        start = eye + np.array((0.019 * unit, -0.004, 0.0))
        return [[start, start + np.array((0.016 * unit, 0.01, step * unit))] for step in (0.008, -0.001, -0.009)], 0.007, True
    if place == 'NECK_LINES':
        high = [marks["neck front"][2] + step * unit for step in (-0.004, 0.016)]
        return [[np.array((x * unit, -0.1, z)) for x in (-0.03, 0.0, 0.03)] for z in high], 0.010, False
    raise ToolError("a figure has no place called {!r}; its places: {:s}".format(place, ", ".join(places())))


def onto(figure, path):
    """Places near a figure, put on its skin: in the world."""
    mesh = figure.data
    tree = BVHTree.FromPolygons([v.co[:] for v in mesh.vertices], [p.vertices[:] for p in mesh.polygons])
    found = []
    for a, b in zip(path[:-1], path[1:]):
        for step in range(6):
            place = Vector(a + (b - a) * (step / 6.0))
            hit = tree.ray_cast(Vector((place.x, place.y - 0.08, place.z)), Vector((0, 1, 0)), 0.2)[0]
            found.append(hit if hit is not None else tree.find_nearest(place)[0])
    hit = tree.ray_cast(Vector(path[-1]) + Vector((0, -0.08, 0)), Vector((0, 1, 0)), 0.2)[0]
    found.append(hit if hit is not None else tree.find_nearest(Vector(path[-1]))[0])
    return [np.array(figure.matrix_world @ p) for p in found]


def named_place(figure, place, width=None):
    """The points of a figure at a named place, both sides."""
    if skeleton.LANDMARKS not in figure:
        raise ToolError("{:s} is not a figure from add_person, so it has no places by name: point at it on a picture".format(one_line(figure.name)))
    paths, wide, both = _paths(figure, place)
    unit = figure.get("aratasi_scale", 1.0) * sum(abs(s) for s in figure.scale) / 3
    width = width if width else wide * unit
    chosen = np.zeros(len(figure.data.vertices), bool)
    for path in paths:
        on = onto(figure, path)
        chosen |= under(figure, on, width)
        if both:
            chosen |= under(figure, _mirrored(figure, np.array(on)), width)
    return chosen, width


# -----------------------------------------------------------------------------
# The tool

def size_of(points):
    span = points.max(axis=0) - points.min(axis=0)
    return " x ".join("{:.0f}".format(v * 1000) for v in span) + " mm"


def _along_it(places, most=8):
    """A few places along what was marked, on the surface, as points for brush strokes."""
    keep = np.unique(np.linspace(0, len(places) - 1, min(most, len(places))).round().astype(int))
    return [[round(float(v), 4) for v in places[i]] for i in keep]


def _done(obj, chosen, name, said, paths=()):
    from . import closeup, healing
    name_part(obj, chosen, name)
    points, _normals = shape(obj)
    picked = points[chosen]
    words = "{!r} on {:s}: {:s}, {:d} points, {:s}, its middle at {!s}. Unevenness there: {:s}.".format(
        name, one_line(obj.name), said, int(chosen.sum()), size_of(picked), [round(float(v), 4) for v in picked.mean(axis=0)], healing.measured(obj, chosen))
    if any(slot.material is not None and slot.material.use_nodes and any(n.type in {'BUMP', 'NORMAL_MAP'} for n in slot.material.node_tree.nodes)
           for slot in obj.material_slots):
        words += " Its surface also draws fine lines, which that figure does not count."
    words += " Every tool takes it as part; edit_part with do HEAL takes away creases, bumps and dents in it."
    if paths:
        words += " Points along it, for a brush stroke of sculpt or paint: " + " and ".join(str(_along_it(path)) for path in paths) + "."
    picture = closeup.marked(obj, chosen)
    if picture is None:
        return words
    return words + " The picture shows it in red, from straight on and from the side: if the red is not on what was meant, mark again.", picture


def mark(args):
    """The tool ``mark``."""
    if args.get("place"):
        obj = find(args["name"]) if args.get("name") else None
        if obj is None:
            raise ToolError("place needs name, the figure")
        chosen, width = named_place(obj, args["place"], args["width"] / 1000 if args.get("width") else None)
        if chosen.sum() < 8:
            raise ToolError("that place could not be found on {:s}: point at it on a picture".format(one_line(obj.name)))
        lines, _wide, both = _paths(obj, args["place"])
        along = []
        for line in lines:
            on = onto(obj, line)
            along += [on, _mirrored(obj, np.array(on))] if both else [on]
        return _done(obj, chosen, args.get("as") or args["place"].lower().replace("_", " "), "the {:s}, {:.0f} mm wide".format(args["place"].lower().replace("_", " "), width * 1000),
                     along[:4])
    if args.get("part") and args.get("name"):  # One that is there already, to be looked at.
        obj = find(args["name"])
        group = obj.vertex_groups.get(args["part"]) if obj.type == 'MESH' else None
        if group is None:
            raise ToolError("{:s} has no part called {!r}".format(one_line(obj.name), args["part"]))
        chosen = np.array([any(g.group == group.index for g in v.groups) for v in obj.data.vertices])
        if not chosen.any():
            raise ToolError("no point is in the part {!r}".format(args["part"]))
        from . import closeup, healing
        words = "{!r} on {:s}: {:s}, {:d} points. Unevenness there: {:s}.".format(
            args["part"], one_line(obj.name), size_of(shape(obj)[0][chosen]), int(chosen.sum()), healing.measured(obj, chosen))
        picture = closeup.marked(obj, chosen)
        return words if picture is None else (words, picture)
    given = args.get("points")
    if not given:
        raise ToolError("say where: points on a picture, each [from the left, from the top] as shares from 0 to 1, or place on a figure")
    shot = _shot(args.get("picture"))
    flat = []
    for point in given:
        if not (isinstance(point, (list, tuple)) and len(point) == 2 and all(0.0 <= float(v) <= 1.0 for v in point)):
            raise ToolError("each point is [from the left, from the top], two shares of the picture from 0 to 1")
        flat.append((float(point[0]), float(point[1])))
    kind = args.get("shape") or ('SPOT' if len(flat) == 1 else 'LINE')
    if kind == 'OUTLINE' and len(flat) < 3:
        raise ToolError("an outline needs at least three points")
    obj = find(args["name"]) if args.get("name") else None
    obj, chosen, said, along = region(shot, flat, obj, kind, args["width"] / 1000 if args.get("width") else None, bool(args.get("mirror")))
    return _done(obj, chosen, args.get("as") or next_name(obj), said, [along])


def region(shot, flat, obj, kind, width, mirror):
    """
    The points under a spot, a line or an outline drawn on a picture, each place ``(from the left, from the top)`` in shares.
    ``obj`` None takes the thing that is seen there; ``width`` is in metres, None for one that fits what was drawn.
    Returns ``(object, which of its points, what it was in words, the places on the surface under what was drawn)``.
    """
    # Walk along what was drawn, so that the line lies on the surface and does not cut through it.
    walk = flat if kind == 'SPOT' else flat + flat[:1] if kind == 'OUTLINE' else flat
    steps = [walk[0]]
    for (au, av), (bu, bv) in zip(walk[:-1], walk[1:]):
        many = max(1, int(math.hypot(bu - au, bv - av) / 0.01))
        steps += [(au + (bu - au) * i / many, av + (bv - av) * i / many) for i in range(1, many + 1)]
    hits = []
    for u, v in steps:
        found = hit(shot, u, v, obj)
        if found is None:
            continue
        if obj is None:
            obj = found[1]
        hits.append(np.array(found[0]))
    if not hits:
        raise ToolError("nothing{:s} is seen at those places of the picture".format(" of " + one_line(obj.name) if obj is not None else ""))
    if kind == 'OUTLINE':
        points, normals = shape(obj)
        seen = shares(shot, points)
        depth = shares(shot, np.array(hits))[:, 2]
        # What is circled may stand well out of the rim that was drawn, as a nose does; what lies far behind it is not meant.
        across = float(np.linalg.norm(np.ptp(np.array(hits), axis=0)))
        inside = _inside(seen[:, :2], flat)
        toward = np.array(shot["matrix"].to_3x3() @ Vector((0, 0, 1)))
        chosen = inside & (normals @ toward > 0.05) & (seen[:, 2] > depth.min() - 0.8 * across) & (seen[:, 2] < depth.max() + 0.3 * across)
        if chosen.any():
            seeds = [int(np.linalg.norm(points - place, axis=1).argmin()) for place in hits]
            chosen = _joined(obj, chosen | np.isin(np.arange(len(points)), seeds), seeds)
        said = "the area inside the outline"
    else:
        span = float(np.linalg.norm(np.ptp(np.array(hits), axis=0)))
        width = width or max(span * 0.25, obj.dimensions.length * 0.008)
        chosen = under(obj, hits, width, mirror)
        said = "{:s}, {:.1f} mm wide{:s}".format("a spot" if kind == 'SPOT' else "a line", width * 1000, ", and its mirror image" if mirror else "")
    if chosen.sum() < 3:
        raise ToolError("only {:d} points lie there: make it wider, or rebuild the shape finer first (sculpt with detail)".format(int(chosen.sum())))
    return obj, chosen, said, hits
