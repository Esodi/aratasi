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
import numpy
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .. import copies, desk, motion, project, stages
from .base import ToolError, alike, figure, find_mesh, in_viewport, meant, one_line, rounded, touch, vector

_MOST_CUT = 1_500_000  # Points of all shapes that are cut out of another at once.
_FACING = {
    "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0), "+Z": (0, 0, 1), "-Z": (0, 0, -1)}


def _volume(obj):
    """``(cubic metres in the scene, whether it is closed)``, without modifiers."""
    work = bmesh.new()
    try:
        work.from_mesh(obj.data)
        work.transform(obj.matrix_world)
        closed = all(edge.is_manifold for edge in work.edges) and len(work.faces) > 0
        return abs(work.calc_volume()), closed
    finally:
        work.free()


def _cutters(name):
    """The shapes meant by ``name``: one object, all copies of one, or everything in a collection."""
    if meant(name) not in bpy.context.scene.objects:
        plain = str(name).strip().lower()
        folder = next((c for c in bpy.context.scene.collection.children_recursive if c.name.lower() == plain), None)
        found = [obj for obj in folder.all_objects if obj.type == 'MESH'] if folder is not None else []
        if found:
            return found
    obj = find_mesh(name)
    return [obj, *(source for source, *_rest in copies.sources(obj) if source.type == 'MESH')]


def _dents(low, high, box):
    """Said when what was cut is only let into the side it is on, and does not come out at the other."""
    said = []
    for i, axis in enumerate("xyz"):
        starts, ends = box[0][i] <= low[i], box[1][i] >= high[i]
        if starts and ends:
            return ""
        if starts or ends:
            deep = box[1][i] - low[i] if starts else high[i] - box[0][i]
            said.append("{:s} m deep in {:s}, of {:s}".format(figure(deep), axis, figure(high[i] - low[i])))
    return ". They are not holes that go through, but dents " + " and ".join(said) if said else ""


def combine(args):
    """The tool ``combine``: cut one solid out of another, or melt the two together, for good."""
    obj, others = find_mesh(args["name"]), _cutters(args["other"])
    if obj in others:
        raise ToolError("name and other are the same object" if len(others) == 1 else "{:s} is one of {:s} itself".format(obj.name, args["other"]))
    other = others[0]
    if len(others) == 1 and not args.get("keep") and copies.TAG not in other:
        shown = copies.shown_by(other)
        if shown:
            raise ToolError(
                "{0:s} would be used up by this, and the {1:d} copies in {2:s} are drawn from it, so all of them would be gone. If each of them should make "
                "its own hole, give other {2:s} and keep true. If {0:s} itself should get an opening, as a frame does, give name {0:s} and other what "
                "cuts it".format(one_line(other.name), sum(thing[copies.TAG] for thing in shown), one_line(shown[0].name)))
    many = sum(thing.get(copies.TAG, 1) for thing in others)
    called = other.name if many == 1 else "{:s} ({:d} shapes)".format(one_line(args["other"]), many)
    how = args["how"]
    stages.set_mode('OBJECT')
    view_layer = bpy.context.view_layer
    view_layer.update()

    low, high = motion._bounds(obj)
    if copies.TAG in other and len(other.data.vertices) * sum(len(source.data.vertices) for source in others[1:]) > _MOST_CUT:
        raise ToolError("{:s} is too much to work into one shape at once. Do it with a smaller block, and repeat that".format(called))
    boxes = [motion._bounds(thing) for thing in others]
    from_, to = ([f(box[side][i] for box in boxes) for i in range(3)] for side, f in ((0, min), (1, max)))
    if any(from_[i] > high[i] + 1e-6 or to[i] < low[i] - 1e-6 for i in range(3)):
        raise ToolError("{:s} and {:s} do not touch: {:s} reaches from {!s} to {!s}, {:s} from {!s} to {!s}. Move one of them first".format(
            obj.name, called, obj.name, rounded(low), rounded(high), called, rounded(from_), rounded(to)))
    original, with_it = obj.data, alike(obj, args)
    whole = obj.data.copy()  # To go back to if nothing comes of it.
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    before, closed = _volume(obj)
    # For closed shapes there is a way that is many times faster, which counts with hundreds of holes.
    points = len(obj.data.vertices) + sum(len(thing.data.vertices) for thing in others)
    ways = ('MANIFOLD', 'EXACT') if closed and (many > 8 or points > 20_000) and all(_volume(thing)[1] for thing in others if copies.TAG not in thing) \
        else ('EXACT',)
    place, shown = other.matrix_world.copy(), [thing.hide_viewport for thing in others]
    if how == 'CUT' and len(others) == 1:
        # Ending exactly where the other ends leaves a skin. A hair longer, it goes through.
        near = [touch(high[i] - low[i], 1e-5) for i in range(3)]
        flush = [abs(from_[i] - low[i]) <= near[i] and abs(to[i] - high[i]) <= near[i] for i in range(3)]
        middle = Vector([(a + b) / 2 for a, b in zip(from_, to)])
        stretch = Matrix.Diagonal((*(1.02 if flat else 1.0 for flat in flush), 1.0))
        other.matrix_world = Matrix.Translation(middle) @ stretch @ Matrix.Translation(-middle) @ place
    for thing in others:
        thing.hide_viewport = False
    folder = None
    try:
        if len(others) > 1:
            folder = bpy.data.collections.new("Combine")
            bpy.context.scene.collection.children.link(folder)
            for thing in others:
                folder.objects.link(thing)
        for way in ways:
            try:
                modifier = obj.modifiers.new("Combine", 'BOOLEAN')
                modifier.show_viewport = False  # Otherwise it is worked out once more than needed.
                modifier.solver = way
                if folder is not None:
                    modifier.operand_type, modifier.collection = 'COLLECTION', folder
                else:
                    modifier.object = other
                modifier.operation = {'CUT': 'DIFFERENCE', 'JOIN': 'UNION', 'COMMON': 'INTERSECT'}[how]
                obj.modifiers.move(len(obj.modifiers) - 1, 0)
                with copies.solid(other), in_viewport(), bpy.context.temp_override(
                        object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                    view_layer.update()
                    bpy.ops.object.modifier_apply(modifier=modifier.name)
                after, still_closed = _volume(obj)
                if way == ways[-1] or still_closed and after > 0 and abs(after - before) > before * 1e-6:
                    break
                obj.data = whole.copy()
            except RuntimeError as ex:
                left = obj.modifiers.get("Combine")
                if left is not None:
                    obj.modifiers.remove(left)
                if way != ways[-1]:
                    continue
                obj.data = original if original.users else whole
                raise ToolError("that did not work: {!s}".format(ex)) from None
    finally:
        other.matrix_world = place
        for thing, hidden in zip(others, shown):
            thing.hide_viewport = hidden
        if folder is not None:
            bpy.data.collections.remove(folder)
    if not obj.data.polygons or how == 'CUT' and abs(after - before) <= before * 1e-6:
        empty = not obj.data.polygons
        obj.data = whole if obj.data == original else original
        raise ToolError("nothing {:s}, so everything is as it was. Compare where the two are with measure".format(
            "would be left of " + obj.name if empty else "of {:s} is inside {:s}".format(obj.name, called)))
    bpy.data.meshes.remove(whole)
    for copy in with_it:
        copy.data = obj.data
        desk.now().along.add(copy.name)
    if with_it and not original.users:
        bpy.data.meshes.remove(original)
    size = [b - a for a, b in zip(from_, to)]
    text = "{:s}: the volume of {:s} went from {:.6g} to {:.6g} cubic metres, it has {:d} points now".format(
        {'CUT': "cut {:s} out of {:s}, {:.6g} m wide in x, {:.6g} m wide in y and {:.6g} m high",
         'JOIN': "melted {:s} into {:s}", 'COMMON': "kept what {:s} shares with {:s}"}[how].format(called, obj.name, *size),
        obj.name, before, after, len(obj.data.vertices))
    if with_it:
        text += ". Its {:d} copies have the new shape too".format(len(with_it))
    if how == 'CUT' and all(low[i] < from_[i] - 1e-9 and to[i] < high[i] - 1e-9 for i in range(3)):
        text += ". WARNING: {:s} came out nowhere, so this made a closed hollow inside that nobody can see, not an opening. For an opening it has to be " \
            "longer than {:s} in the direction it goes through".format(called, obj.name)
    if how == 'CUT' and many > 1:
        # Hundreds of dents where holes were meant look the same in numbers of points.
        text += _dents(low, high, boxes[0])
    if closed and not still_closed:
        text += ". WARNING: the surface has open edges now; check_scene with its name shows them"
    if args.get("keep"):
        return text + ". {:s} is still there".format(called)
    planned = desk.now().plan.parts if desk.now().plan is not None else {}
    if "keep" not in args and any(thing.name in planned for thing in others):
        return text + ". {:s} is still there, because it is a part of your plan. If it was only there to cut, delete it".format(called)
    for thing in others:
        bpy.data.objects.remove(thing)
    return text + ". {:s} is removed, as its shape is in {:s} now".format(called, obj.name)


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
    return ", ".join("{:s} {:s} to {:s}".format(
        axis, figure(min(p[i] for p in points)), figure(max(p[i] for p in points))) for i, axis in enumerate("xyz"))


def read_mesh(args):
    obj = find_mesh(args["name"])
    element = args.get("element", 'VERT')
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    if args.get("points"):
        lines = []
        inverse = matrix.inverted_safe()
        tree = None
        if obj.mode == 'EDIT':  # There is no finished surface to ask while its parts are open.
            with _open(obj) as mesh:
                tree = BVHTree.FromBMesh(mesh)
        for point in args["points"][:100]:
            point = vector(point, "point")
            if tree is not None:
                location, normal, face, _far = tree.find_nearest(inverse @ point)
                found = location is not None
            else:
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


def _matcher(args, element, matrix, part=None):
    """A test for one element, from everything the request says about which are meant."""
    tests = []
    if part is not None:
        tests.append(lambda item: item.index in part if element == 'VERT' else all(v.index in part for v in item.verts))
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
        raise ToolError("say which: all, part, indices, facing, box_min, box_max, near, boundary or non_manifold")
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
        part = None
        if "part" in args:
            if args["part"] not in obj.vertex_groups:
                raise ToolError("{:s} has no part called {!r}; its parts: {:s}".format(
                    obj.name, args["part"], ", ".join(project.parts_of(obj)) or "none"))
            part = project.points_of(obj, args["part"])
        matches = _matcher(args, element, matrix, part)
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


def _extent(points):
    low = Vector(min(p[i] for p in points) for i in range(3))
    high = Vector(max(p[i] for p in points) for i in range(3))
    return low, high


def move_vertices(args):
    obj = find_mesh(args["name"])
    by = vector(args["by"], "by") if "by" in args else None
    scale = vector(args["scale"], "scale") if "scale" in args else None
    turn = None
    if "rotate" in args:
        turn = Euler([math.radians(a) for a in vector(args["rotate"], "rotate")]).to_matrix()
    push = args.get("along_normals")
    targets = args.get("to")
    steps = [step for step in (by, scale, turn, push) if step is not None]
    if targets is not None and steps:
        raise ToolError("to gives the new places outright; leave by, scale, rotate and along_normals out")
    if targets is None and not steps:
        raise ToolError("say what to do: by, to, scale, rotate or along_normals")
    if obj.data.shape_keys is not None and obj.mode != 'EDIT':
        raise ToolError("{:s} has shape keys; move its points in edit mode (select_mesh first)".format(obj.name))
    bpy.context.view_layer.update()
    matrix = obj.matrix_world
    inverse = matrix.inverted_safe()
    normal_matrix = matrix.to_3x3().inverted_safe().transposed()
    falloff = max(args.get("falloff", 0.0), 0.0)
    with _open(obj, write=True) as mesh:
        if "indices" in args:
            indices = [int(i) for i in args["indices"]]
            if not indices or any(not 0 <= i < len(mesh.verts) for i in indices):
                raise ToolError("points are numbered 0 to {:d}".format(len(mesh.verts) - 1))
        else:
            indices = [v.index for v in mesh.verts if v.select]
            if not indices:
                raise ToolError("no points of {:s} are selected; give indices or use select_mesh".format(obj.name))
        if targets is not None and len(targets) != len(indices):
            raise ToolError("to needs one position for each of the {:d} points".format(len(indices)))
        positions = [matrix @ v.co for v in mesh.verts]
        normals = [(normal_matrix @ v.normal).normalized() for v in mesh.verts] if push is not None else None
        low, high = _extent([positions[i] for i in indices])
        pivot = vector(args["pivot"], "pivot") if "pivot" in args else (low + high) / 2

        def offset(index):
            """How far the operations carry one point."""
            point = positions[index].copy()
            if push is not None:
                point += normals[index] * push
            if scale is not None:
                point = pivot + Vector(a * b for a, b in zip(point - pivot, scale))
            if turn is not None:
                point = pivot + turn @ (point - pivot)
            if by is not None:
                point += by
            return point - positions[index]

        if targets is None:
            offsets = {index: offset(index) for index in indices}
        else:
            offsets = {index: vector(target, "to") - positions[index] for index, target in zip(indices, targets)}
        others = {}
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
                    full = offset(vert.index) if targets is None else offsets[nearest]
                    others[vert.index] = full * weight * weight * (3 - 2 * weight)
        before = _extent(positions)
        for index, change in (*offsets.items(), *others.items()):
            mesh.verts[index].co = inverse @ (positions[index] + change)
        after = [matrix @ v.co for v in mesh.verts]
        furthest = max(change.length for change in (*offsets.values(), *others.values()))
        low, high = _extent(after)
        chosen = _span([after[i] for i in offsets])
    around = " and {:d} around them by less".format(len(others)) if others else ""
    return ("moved {:d} points of {:s}{:s}; the furthest went {:.5g} m. They now span {:s}. The size of its points "
            "went from {!s} to {!s}".format(len(offsets), obj.name, around, furthest, chosen,
                                            rounded(before[1] - before[0]), rounded(high - low)))


def counted(obj):
    """What a mesh is made of and what is wrong with it, counted at once, so that millions of points are no trouble."""
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    mesh = obj.data
    points, edges, corners, faces = (len(part) for part in (mesh.vertices, mesh.edges, mesh.loops, mesh.polygons))

    def read(items, name, count, kind):
        values = numpy.empty(count, kind)
        items.foreach_get(name, values)
        return values

    ends = numpy.bincount(read(mesh.edges, "vertices", edges * 2, numpy.int32), minlength=points)
    sides = numpy.bincount(read(mesh.loops, "edge_index", corners, numpy.int32), minlength=edges)
    long = read(mesh.polygons, "loop_total", faces, numpy.int32)
    where = read(mesh.vertices, "co", points * 3, numpy.float32).reshape(-1, 3)
    size = float((where.max(axis=0) - where.min(axis=0)).max()) if points else 0.0
    found = {
        "points": points, "faces": faces, "triangles": int((long == 3).sum()), "many": int((long > 4).sum()),
        "loose": int((ends == 0).sum()), "holes": int((sides == 1).sum()), "tangled": int(((sides == 0) | (sides > 2)).sum()),
        "flat": int((read(mesh.polygons, "area", faces, numpy.float32) < (size * 1e-6) ** 2).sum()), "size": size, "inward": False}
    if faces and not found["holes"] and not found["tangled"]:
        mesh.calc_loop_triangles()
        a, b, c = where[read(mesh.loop_triangles, "vertices", len(mesh.loop_triangles) * 3, numpy.int32)].reshape(-1, 3, 3).astype(
            numpy.float64).transpose(1, 0, 2)
        found["inward"] = bool(numpy.einsum('ij,ij->', a, numpy.cross(b, c)) < 0)
    return found


def analyse(obj):
    """Faults an expert looks for before calling a shape finished."""
    state = counted(obj)
    if not state["points"]:
        return "{:s} has no points".format(obj.name)
    lines = ["{:s}: {:d} points, {:d} faces ({:d} triangles, {:d} with more than four sides)".format(
        obj.name, state["points"], state["faces"], state["triangles"], state["many"])]
    lines.append("open edges (holes or borders): {:d}; edges shared by more than two faces or loose: {:d}; "
                 "loose points: {:d}; faces with no area: {:d}".format(state["holes"], state["tangled"], state["loose"], state["flat"]))
    size = max(state["size"], 1e-9)
    where = numpy.empty(state["points"] * 3, numpy.float32)
    obj.data.vertices.foreach_get("co", where)
    where = where.reshape(-1, 3)
    tree = KDTree(len(where))
    for index, place in enumerate(where.tolist()):
        tree.insert(place, index)
    tree.balance()
    # Of a very fine mesh so many are looked at as tell the same.
    step = max(len(where) // 60_000, 1)
    some = where[::step].tolist()
    doubles = sum(len(tree.find_range(place, size * 1e-5)) > 1 for place in some)
    lines.append("points on top of each other: {:s}{:d}".format("about " if step > 1 and doubles else "", doubles * step))
    if 0 < state["faces"] <= 200_000:
        with _open(obj) as mesh:
            faces = BVHTree.FromBMesh(mesh)
            corners = [{v.index for v in f.verts} for f in mesh.faces]
            crossing = sum(1 for a, b in faces.overlap(faces) if a < b and not corners[a] & corners[b])
        lines.append("pairs of faces passing through each other: {:d}".format(crossing))
    if state["inward"]:
        lines.append("the normals point inwards (mesh.normals_make_consistent fixes it)")
    for axis, name in enumerate("XYZ"):
        matched = 0
        for place in some:
            mirrored = list(place)
            mirrored[axis] = -mirrored[axis]
            matched += tree.find(mirrored)[2] <= size * 0.002
        lines.append("symmetry across {:s}: {:d}%".format(name, round(100 * matched / len(some))))
    return "\n".join(lines)
