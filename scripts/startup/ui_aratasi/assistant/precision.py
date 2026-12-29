# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Exact measuring, placing and building, so that sizes and positions are right to
a hundredth of a millimetre instead of judged from a picture.

All positions are in metres in the scene. Sizes count modifiers, as seen.
"""

import contextlib
import math

import bmesh
import bpy
import numpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .. import copies, motion, stages
from . import maths
from .base import ToolError, figure, find, one_line, rounded, vector

_SOLID = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
_MAX_BUILT = 2_000_000  # Points of one built surface.
_MAX_COMPARED = 100_000  # Points looked at to find how close two surfaces are.


@contextlib.contextmanager
def _shape(obj):
    """The mesh of an object as it will be seen, or None if it has no surface."""
    if obj.type not in _SOLID:
        yield None
        return
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        yield mesh
    finally:
        evaluated.to_mesh_clear()


def _surface(obj):
    """``(points in the scene, faces)``; the object's own origin if it has no points."""
    with _shape(obj) as mesh:
        if mesh is None or not len(mesh.vertices):
            return numpy.array([obj.matrix_world.translation], dtype=numpy.float64), []
        local = numpy.empty(len(mesh.vertices) * 3, dtype=numpy.float32)
        mesh.vertices.foreach_get("co", local)
        faces = [tuple(polygon.vertices) for polygon in mesh.polygons]
    matrix = numpy.array(obj.matrix_world, dtype=numpy.float64)
    return local.reshape(-1, 3).astype(numpy.float64) @ matrix[:3, :3].T + matrix[:3, 3], faces


def bounds(obj):
    """The lowest and highest corner of what an object takes up."""
    if copies.TAG in obj:
        return motion._bounds(obj)
    points = _surface(obj)[0]
    return Vector(points.min(axis=0)), Vector(points.max(axis=0))


def hole(obj):
    """How wide the hole through the middle of a ring, tube or washer is, at its narrowest, or None if there is none."""
    if obj.type not in _SOLID or copies.TAG in obj:
        return None
    points, faces = _surface(obj)
    turn = obj.matrix_world.to_3x3().normalized()
    own = points @ numpy.array(turn, numpy.float64)
    middle = turn @ Vector((own.min(axis=0) + own.max(axis=0)) / 2)
    tree = BVHTree.FromPolygons(points.tolist(), faces)
    for k in range(3):
        if any(tree.ray_cast(middle, way)[0] is not None for way in (turn.col[k], -turn.col[k])):
            continue
        a, b = turn.col[(k + 1) % 3], turn.col[(k + 2) % 3]
        # A hair beside the middle: exactly along an edge of the surface a ray finds nothing.
        start = middle + turn.col[k] * (own[:, k].max() - own[:, k].min()) * 1.7e-3
        away = []
        for i in range(48):
            angle = math.tau * (i + 0.137) / 48
            away.append(tree.ray_cast(start, a * math.cos(angle) + b * math.sin(angle))[3])
            if away[-1] is None:
                break
        else:
            return min(one + other for one, other in zip(away, away[24:]))
    return None


def shift(obj, move):
    """Move an object by an amount in the scene, whatever it is parented to."""
    if obj.parent is None:
        obj.location += move
    else:
        world = obj.matrix_world.copy()
        world.translation += move
        obj.matrix_world = world


# -----------------------------------------------------------------------------
# Measuring

def _describe(obj):
    low, high = bounds(obj)
    lines = ["{:s}: size {!s}, from {!s} to {!s}, centre {!s}".format(
        obj.name, rounded(high - low), rounded(low), rounded(high), rounded((low + high) / 2))]
    with _shape(obj) as mesh:
        if mesh is None or not len(mesh.polygons) or len(mesh.polygons) > 500_000:
            return lines
        work = bmesh.new()
        try:
            work.from_mesh(mesh)
            work.transform(obj.matrix_world)
            area = sum(face.calc_area() for face in work.faces)
            closed = all(edge.is_manifold for edge in work.edges)
            volume = "volume {:.6g} m3".format(abs(work.calc_volume(signed=True))) if closed else \
                "not closed, so it has no volume"
        finally:
            work.free()
    lines.append("surface area {:.6g} m2, {:s}".format(area, volume))
    return lines


def _between(first, second):
    low_a, high_a = bounds(first)
    low_b, high_b = bounds(second)
    gaps = ", ".join("{:s} {:s}".format(axis, figure(max(low_b[i] - high_a[i], low_a[i] - high_b[i])))
                     for i, axis in enumerate("xyz"))
    lines = ["between the two boxes, along each axis (less than 0 means they overlap on it): {:s}".format(gaps),
             "centre of {:s} minus centre of {:s}: {!s}".format(
                 second.name, first.name, rounded((low_b + high_b) / 2 - (low_a + high_a) / 2))]
    points_a, faces_a = _surface(first)
    points_b, faces_b = _surface(second)
    if faces_a and faces_b and len(points_a) + len(points_b) <= _MAX_COMPARED:
        tree_a = BVHTree.FromPolygons(points_a.tolist(), faces_a)
        tree_b = BVHTree.FromPolygons(points_b.tolist(), faces_b)
        if tree_a.overlap(tree_b):
            lines.append("their surfaces cross each other")
        else:
            nearest = min(min(tree.find_nearest(point)[3] for point in points.tolist())
                          for tree, points in ((tree_b, points_a), (tree_a, points_b)))
            lines.append("their surfaces do not cross; at the closest they are {:s} m apart".format(figure(nearest)))
    return lines


def measure(args):
    lines = []
    if args.get("name"):
        first = find(args["name"])
        lines += _describe(first)
        if args.get("other"):
            second = find(args["other"])
            lines += _describe(second) + _between(first, second)
    points = [vector(point, "point") for point in args.get("points", ())][:100]
    if len(points) == 1:
        raise ToolError("a distance needs two points")
    for a, b in zip(points, points[1:]):
        lines.append("from {!s} to {!s}: {:s} m (x {:s}, y {:s}, z {:s})".format(
            rounded(a), rounded(b), figure((b - a).length), *map(figure, b - a)))
    if len(points) == 3:
        sides = points[0] - points[1], points[2] - points[1]
        if all(side.length > 1e-9 for side in sides):
            lines.append("angle at the middle point: {:g} degrees".format(
                round(math.degrees(sides[0].angle(sides[1])), 3)))
    if not lines:
        raise ToolError("give a name, or points")
    return "\n".join(lines)


def calculate(args):
    values = {}
    for name, number in (args.get("values") or {}).items():
        if not isinstance(number, (str, int, float)) or isinstance(number, bool):
            raise ToolError("{:s} needs a number".format(one_line(name)))
        values[name] = maths.formula(number, values)(values) if isinstance(number, str) else float(number)
    return "\n".join("{:s} = {:.10g}".format(one_line(text), maths.formula(text, values)(values))
                     for text in args["formulas"][:100])


# -----------------------------------------------------------------------------
# Placing

def _side(low, high, which, axis):
    return {'MIN': low[axis], 'CENTER': (low[axis] + high[axis]) / 2, 'MAX': high[axis]}[which]


def place(args):
    """Put an object exactly against another one, or at exact coordinates."""
    obj = find(args["name"])
    other = find(args["against"]) if args.get("against") else None
    if other is obj:
        raise ToolError("an object cannot be placed against itself")
    rules = [(index, args[axis]) for index, axis in enumerate("xyz") if axis in args]
    if not rules:
        raise ToolError("say where along x, y or z")
    from . import repeating
    repeating.in_line(obj, args)
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    low, high = bounds(obj)
    theirs = bounds(other) if other is not None else None
    move, stood, others = Vector(), obj.matrix_world.copy(), repeating.company(obj, args)
    for index, rule in rules:
        target = rule.get("offset", 0.0)
        if theirs is not None:
            target += _side(*theirs, rule.get("theirs", 'CENTER'), index)
        move[index] = target - _side(low, high, rule.get("mine", 'CENTER'), index)
    shift(obj, move)
    bpy.context.view_layer.update()
    low, high = bounds(obj)
    text = "moved {:s} by {!s}; it now goes from {!s} to {!s}".format(
        obj.name, rounded(move), rounded(low), rounded(high))
    return text + repeating.follow(others, stood, obj)


# -----------------------------------------------------------------------------
# Surfaces from mathematics

def _grid(columns, rows, wrap_u, wrap_v):
    """Faces joining points laid out ``columns`` by ``rows``, rows running fastest."""
    faces = []
    for i in range(columns if wrap_u else columns - 1):
        k = (i + 1) % columns
        for j in range(rows if wrap_v else rows - 1):
            m = (j + 1) % rows
            faces.append((i * rows + j, k * rows + j, k * rows + m, i * rows + m))
    return faces


def _revolved(args):
    """A profile of [distance from the axis, height] turned around the Z axis."""
    profile = args["profile"]
    if not 2 <= len(profile) <= 1000 or any(len(p) != 2 or p[0] < 0 for p in profile):
        raise ToolError("profile is 2 to 1000 pairs of [radius, height], with no radius below 0")
    if max(p[0] for p in profile) <= 0 or len({(p[0], p[1]) for p in profile}) < 2:
        raise ToolError("this profile has no surface: it needs at least two different points, and one away from the axis")
    segments = min(max(int(args.get("segments", 64)), 3), 4096)
    angle = args.get("angle", 360)
    if not 0 < angle <= 360:
        raise ToolError("angle is more than 0 and at most 360 degrees")
    full = angle > 360 - 1e-9
    columns = segments if full else segments + 1
    if columns * len(profile) > _MAX_BUILT:
        raise ToolError("that is more than {:d} points; use fewer segments, and add_modifier SUBSURF for smoothness".format(_MAX_BUILT))
    points = []
    for i in range(columns):
        turn = math.radians(angle) * i / segments
        points += [(radius * math.cos(turn), radius * math.sin(turn), height) for radius, height in profile]
    return points, _grid(columns, len(profile), full, False)


def _from_formulas(args):
    functions = [maths.formula(args[axis], ("u", "v")) for axis in "xyz"]
    spans = [args.get(key, (0.0, 1.0)) for key in "uv"]
    if any(len(span) != 2 for span in spans):
        raise ToolError("u and v are each [from, to]")
    steps = [min(max(int(args.get(key, 64)), 1), 4096) for key in ("u_steps", "v_steps")]
    wraps = [bool(args.get(key)) for key in ("close_u", "close_v")]
    if any(wrap and count < 3 for wrap, count in zip(wraps, steps)):
        raise ToolError("a closed direction needs at least 3 steps")
    columns, rows = (count if wrap else count + 1 for count, wrap in zip(steps, wraps))
    if columns * rows > _MAX_BUILT:
        raise ToolError("that is more than {:d} points; use fewer steps, and add_modifier SUBSURF for smoothness".format(_MAX_BUILT))
    points = []
    for i in range(columns):
        u = spans[0][0] + (spans[0][1] - spans[0][0]) * i / steps[0]
        for j in range(rows):
            values = {"u": u, "v": spans[1][0] + (spans[1][1] - spans[1][0]) * j / steps[1]}
            point = tuple(function(values) for function in functions)
            if max(map(abs, point)) > 1e6:
                raise ToolError("the formulas reach more than 1000 km from the middle; numbers that large are not exact enough. Work at a "
                                "smaller scale, such as 1 to 1000")
            points.append(point)
    return points, _grid(columns, rows, *wraps)


def near_its_middle(points):
    """
    Points around the middle of the thing they form, and where that is, if they are far from it. Numbers are kept with seven digits, so a
    cup whose points are given 50 km away would lose its form.
    """
    low, high = [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]
    size, away = max(b - a for a, b in zip(low, high)), max(map(abs, (*low, *high)))
    if not size > 0 or away < 500 * size:
        return points, (0.0, 0.0, 0.0)
    middle = [(a + b) / 2 for a, b in zip(low, high)]
    return [[a - b for a, b in zip(p, middle)] for p in points], middle


def create_surface(args):
    if "profile" in args:
        points, faces = _revolved(args)
    elif all(axis in args for axis in "xyz"):
        points, faces = _from_formulas(args)
    else:
        raise ToolError("give profile, or all three of the formulas x, y and z")
    points, off = near_its_middle(points)
    location = vector(args.get("location", (0, 0, 0)), "location")
    location = type(location)([a + b for a, b in zip(location, off)])
    mesh = bpy.data.meshes.new(args["name"])
    mesh.from_pydata(points, [], faces)
    if any(off):
        mesh["aratasi_middle"] = off
    work = bmesh.new()
    try:
        work.from_mesh(mesh)
        # Poles and seams: points that the mathematics puts in the same place become one.
        reach = max((max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)), default=0.0)
        bmesh.ops.remove_doubles(work, verts=work.verts, dist=min(1e-6, reach * 1e-6))
        bmesh.ops.recalc_face_normals(work, faces=work.faces)
        closed = all(edge.is_manifold for edge in work.edges)
        if not closed:
            # Of an open surface nobody can say which side is outside. Of ground, a hill or a roof it is the upper one.
            up = sum(face.normal.z * face.calc_area() for face in work.faces)
            if up < -0.3 * sum(face.calc_area() for face in work.faces):
                bmesh.ops.reverse_faces(work, faces=work.faces)
        work.to_mesh(mesh)
    finally:
        work.free()
    if args.get("smooth", True):
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(35))
    mesh.update()
    stages.set_mode('OBJECT')
    obj = bpy.data.objects.new(args["name"], mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    stages.make_active(bpy.context, obj)
    bpy.context.view_layer.update()
    return "added {:s}: {:d} points, {:d} faces, size {!s}, {:s}".format(
        obj.name, len(mesh.vertices), len(mesh.polygons), rounded(obj.dimensions),
        "closed" if closed else "open at its edges")
