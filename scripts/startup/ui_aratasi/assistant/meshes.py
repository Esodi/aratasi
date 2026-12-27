# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Exact work on the points, edges and faces of a mesh: reading them, choosing
them by description, moving them, and checking the shape for faults.

All positions are in metres in the scene, not relative to the object.
"""

import contextlib
import math

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .. import stages
from .base import ToolError, find_mesh, in_viewport, rounded, vector

_FACING = {
    "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0), "+Z": (0, 0, 1), "-Z": (0, 0, -1)}


@contextlib.contextmanager
def _open(obj, write=False):
    """The mesh of an object to work on, whichever mode it is in."""
    if obj.mode == 'EDIT':
        mesh = bmesh.from_edit_mesh(obj.data)
        _index(mesh)
        yield mesh
        if write:
            mesh.normal_update()
            bmesh.update_edit_mesh(obj.data)
        return
    mesh = bmesh.new()
    try:
        mesh.from_mesh(obj.data)
        _index(mesh)
        yield mesh
        if write:
            mesh.to_mesh(obj.data)
            obj.data.update()
    finally:
        mesh.free()


def _index(mesh):
    for sequence in (mesh.verts, mesh.edges, mesh.faces):
        sequence.ensure_lookup_table()
        sequence.index_update()
    mesh.normal_update()


def _sequence(mesh, element):
    return {'VERT': mesh.verts, 'EDGE': mesh.edges, 'FACE': mesh.faces}[element]


def _position(item, element, matrix):
    if element == 'VERT':
        return matrix @ item.co
    if element == 'EDGE':
        return matrix @ ((item.verts[0].co + item.verts[1].co) / 2)
    return matrix @ item.calc_center_median()


def _normal(item, element, matrix):
    if element == 'EDGE':
        normal = item.verts[0].normal + item.verts[1].normal
    else:
        normal = item.normal
    return (matrix.to_3x3().inverted_safe().transposed() @ normal).normalized()


def _span(points):
    if not points:
        return "nothing"
    return ", ".join("{:s} {:g} to {:g}".format(
        axis, round(min(p[i] for p in points), 3), round(max(p[i] for p in points), 3)) for i, axis in enumerate("xyz"))


def read_mesh(args):
    obj = find_mesh(args["name"])
    element = args.get("element", 'VERT')
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    if args.get("points"):
        lines = []
        inverse = matrix.inverted_safe()
        for point in args["points"][:100]:
            point = vector(point, "point")
            found, location, normal, face = obj.closest_point_on_mesh(inverse @ point)
            if not found:
                raise ToolError("{:s} has no surface to look for points on".format(obj.name))
            world = (matrix.to_3x3().inverted_safe().transposed() @ normal).normalized()
            lines.append("nearest to {!s}: {!s}, facing {!s}, on face {:d}".format(
                rounded(point), rounded(matrix @ location), rounded(world), face))
        return "\n".join(lines)
    with _open(obj) as mesh:
        items = list(_sequence(mesh, element))
        total = "{:s}: {:d} points, {:d} edges, {:d} faces; spans {:s}; {:d} points selected".format(
            obj.name, len(mesh.verts), len(mesh.edges), len(mesh.faces),
            _span([matrix @ v.co for v in mesh.verts]), sum(v.select for v in mesh.verts))
        if args.get("selected_only"):
            items = [item for item in items if item.select]
        offset = max(int(args.get("offset", 0)), 0)
        limit = min(max(int(args.get("limit", 60)), 1), 300)
        lines = [total]
        for item in items[offset:offset + limit]:
            place = rounded(_position(item, element, matrix))
            if element == 'VERT':
                lines.append("{:d}: {!s}".format(item.index, place))
            elif element == 'EDGE':
                lines.append("{:d}: points {!s}, middle {!s}".format(item.index, [v.index for v in item.verts], place))
            else:
                lines.append("{:d}: centre {!s}, facing {!s}, points {!s}".format(
                    item.index, place, rounded(_normal(item, element, matrix)), [v.index for v in item.verts][:12]))
        if len(items) > offset + limit:
            lines.append("{:d} more; pass offset to see them".format(len(items) - offset - limit))
    return "\n".join(lines)


def _matcher(args, element, matrix):
    """A test for one element, from everything the request says about which are meant."""
    tests = []
    if "indices" in args:
        wanted = {int(i) for i in args["indices"]}
        tests.append(lambda item: item.index in wanted)
    if "facing" in args:
        axis = Vector(_FACING[args["facing"]])
        limit = math.cos(math.radians(min(max(args.get("angle", 45), 0), 180))) - 1e-5
        tests.append(lambda item: _normal(item, element, matrix).dot(axis) >= limit)
    for key, sign in (("box_min", 1), ("box_max", -1)):
        if key in args:
            corner = vector(args[key], key)
            tests.append(lambda item, corner=corner, sign=sign: all(
                sign * (p - c) >= -1e-5 for p, c in zip(_position(item, element, matrix), corner)))
    if "near" in args:
        centre = vector(args["near"], "near")
        radius = args.get("radius", 0.1)
        tests.append(lambda item: (_position(item, element, matrix) - centre).length <= radius)
    if args.get("boundary"):
        tests.append(lambda item: item.is_boundary if element != 'FACE' else any(e.is_boundary for e in item.edges))
    if args.get("non_manifold"):
        tests.append(lambda item: not item.is_manifold if element != 'FACE' else
                     any(not e.is_manifold for e in item.edges))
    if not tests and not args.get("all"):
        raise ToolError("say which: all, indices, facing, box_min, box_max, near, boundary or non_manifold")
    return lambda item: all(test(item) for test in tests)


def select_mesh(args):
    obj = find_mesh(args["name"])
    element = args.get("element", 'FACE')
    action = args.get("action", 'SET')
    with in_viewport():
        stages.make_active(bpy.context, obj)
        stages.set_mode('EDIT')
        if obj.mode != 'EDIT':
            raise ToolError("{:s} cannot be edited".format(obj.name))
        bpy.context.scene.tool_settings.mesh_select_mode = [element == kind for kind in ('VERT', 'EDGE', 'FACE')]
        bpy.context.view_layer.update()
        matrix = obj.matrix_world
        mesh = bmesh.from_edit_mesh(obj.data)
        _index(mesh)
        matches = _matcher(args, element, matrix)
        chosen = [item for item in _sequence(mesh, element) if not item.hide and matches(item)]
        if action == 'SET':
            for sequence in (mesh.faces, mesh.edges, mesh.verts):
                for item in sequence:
                    item.select_set(False)
        for item in chosen:
            item.select_set(action != 'REMOVE')
        mesh.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        for _ in range(min(max(int(args.get("grow", 0)), 0), 50)):
            bpy.ops.mesh.select_more()
        mesh = bmesh.from_edit_mesh(obj.data)
        _index(mesh)
        selected = [item for item in _sequence(mesh, element) if item.select]
        span = _span([_position(item, element, matrix) for item in selected])
    return "{:d} matched; {:d} {:s}s of {:s} are now selected (in edit mode), spanning {:s}".format(
        len(chosen), len(selected), element.lower().replace("vert", "point"), obj.name, span)


def move_vertices(args):
    obj = find_mesh(args["name"])
    indices = [int(i) for i in args["indices"]]
    by = vector(args["by"], "by") if "by" in args else None
    targets = args.get("to")
    if (by is None) == (targets is None):
        raise ToolError("give either by (one offset) or to (a new position for each point)")
    if targets is not None and len(targets) != len(indices):
        raise ToolError("to needs one position for each of the {:d} points".format(len(indices)))
    if obj.data.shape_keys is not None and obj.mode != 'EDIT':
        raise ToolError("{:s} has shape keys; move its points in edit mode (select_mesh first)".format(obj.name))
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    inverse = matrix.inverted_safe()
    falloff = max(args.get("falloff", 0.0), 0.0)
    with _open(obj, write=True) as mesh:
        if not indices or any(not 0 <= i < len(mesh.verts) for i in indices):
            raise ToolError("points are numbered 0 to {:d}".format(len(mesh.verts) - 1))
        positions = [matrix @ v.co for v in mesh.verts]
        offsets = {}
        for order, index in enumerate(indices):
            offsets[index] = by if by is not None else vector(targets[order], "to") - positions[index]
        if falloff:
            tree = KDTree(len(offsets))
            for index in offsets:
                tree.insert(positions[index], index)
            tree.balance()
            for vert in mesh.verts:
                if vert.index in offsets:
                    continue
                _co, nearest, distance = tree.find(positions[vert.index])
                if distance < falloff:
                    weight = 1 - distance / falloff
                    vert.co = inverse @ (positions[vert.index] + offsets[nearest] * weight * weight * (3 - 2 * weight))
        for index, offset in offsets.items():
            mesh.verts[index].co = inverse @ (positions[index] + offset)
        span = _span([matrix @ mesh.verts[i].co for i in offsets])
    return "moved {:d} points of {:s}; they now span {:s}".format(len(offsets), obj.name, span)


def analyse(obj):
    """Faults an expert looks for before calling a shape finished."""
    with _open(obj) as mesh:
        if not mesh.verts:
            return "{:s} has no points".format(obj.name)
        holes = sum(e.is_boundary for e in mesh.edges)
        tangled = sum(not e.is_manifold and not e.is_boundary for e in mesh.edges)
        loose = sum(not v.link_edges for v in mesh.verts)
        sizes = [len(f.verts) for f in mesh.faces]
        flat = sum(f.calc_area() < 1e-10 for f in mesh.faces)
        lines = ["{:s}: {:d} points, {:d} faces ({:d} triangles, {:d} with more than four sides)".format(
            obj.name, len(mesh.verts), len(mesh.faces), sum(s == 3 for s in sizes), sum(s > 4 for s in sizes))]
        lines.append("open edges (holes or borders): {:d}; edges shared by more than two faces or loose: {:d}; "
                     "loose points: {:d}; faces with no area: {:d}".format(holes, tangled, loose, flat))
        tree = KDTree(len(mesh.verts))
        for vert in mesh.verts:
            tree.insert(vert.co, vert.index)
        tree.balance()
        doubles = sum(len(tree.find_range(v.co, 1e-5)) > 1 for v in mesh.verts)
        lines.append("points on top of each other: {:d}".format(doubles))
        if mesh.faces and len(mesh.faces) <= 200_000:
            faces = BVHTree.FromBMesh(mesh)
            corners = [{v.index for v in f.verts} for f in mesh.faces]
            crossing = sum(1 for a, b in faces.overlap(faces) if a < b and not corners[a] & corners[b])
            lines.append("pairs of faces passing through each other: {:d}".format(crossing))
        if mesh.faces and not holes and not tangled and mesh.calc_volume(signed=True) < 0:
            lines.append("the normals point inwards (mesh.normals_make_consistent fixes it)")
        size = max(obj.dimensions.length, 1e-6)
        for axis, name in enumerate("XYZ"):
            matched = 0
            for vert in mesh.verts:
                mirrored = vert.co.copy()
                mirrored[axis] = -mirrored[axis]
                matched += tree.find(mirrored)[2] <= size * 0.002
            lines.append("symmetry across {:s}: {:d}%".format(name, round(100 * matched / len(mesh.verts))))
    return "\n".join(lines)
