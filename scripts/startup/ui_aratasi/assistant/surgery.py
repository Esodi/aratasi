# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Surgery: one exact change to one region of a finished shape, and to nothing else.

A region is described the way a person would (this part, near here, all that faces up, this piece). What
happens to it is given in metres and degrees. Before anything is written, the shape is compared with what
it was: a change that would tear it, tangle it or turn its faces over is refused, and the answer says how
many points outside the region are where they were, which has to be all of them.

All positions are in metres in the scene.
"""

import heapq
import math

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from .. import project, stages
from . import healing
from .base import ToolError, figure, find_mesh, in_viewport, one_line, rounded, vector
from .meshes import _FACING, _extent, _matcher, _open, _span

MOVES = ('MOVE', 'RESIZE', 'TURN', 'PUSH', 'STRETCH', 'FLATTEN', 'SMOOTH', 'HEAL')  # The points stay the same ones.
CUTS = ('EXTRUDE', 'INSET', 'ROUND', 'CREASE', 'LINE', 'DELETE', 'FILL', 'DETACH')
WHAT = MOVES + CUTS
_WHERE = ("part", "facing", "angle", "box_min", "box_max", "near", "radius", "indices", "all", "selected", "piece")
_MOST = 2_000_000


def _asked(args):
    """The part of the request that says where, or None if it does not."""
    where = {key: args[key] for key in _WHERE if key in args}
    return where if set(where) - {"angle", "radius"} else None


def _mirrored(obj, where):
    """The same description on the other side of the thing."""
    if "indices" in where or "selected" in where:
        raise ToolError("mirror goes with a described region (near, box_min and box_max, facing), not with indices or a selection")
    matrix = obj.matrix_world
    across, origin = matrix.col[0].to_3d().normalized(), matrix.translation

    def over(point):
        return point - 2 * (point - origin).dot(across) * across
    other = dict(where)
    if "near" in where:
        other["near"] = list(over(vector(where["near"], "near")))
    axis = max(range(3), key=lambda i: abs(across[i]))
    if {"box_min", "box_max", "facing"} & set(where) and abs(across[axis]) < 0.999:
        raise ToolError("{:s} stands askew, so a box or a direction has no other side; use near and radius".format(obj.name))
    if "box_min" in where or "box_max" in where:
        low, high = (vector(where[key], key) if key in where else Vector((sign * 1e9,) * 3) for key, sign in (("box_min", -1), ("box_max", 1)))
        a, b = over(low), over(high)
        other["box_min"], other["box_max"] = [min(x, y) for x, y in zip(a, b)], [max(x, y) for x, y in zip(a, b)]
    if "facing" in where and "XYZ"[axis] in where["facing"]:
        other["facing"] = ("-" if where["facing"][0] == "+" else "+") + where["facing"][1]
    return other


def _piece(mesh, matrix, near):
    """The points of the loose piece whose surface is nearest to a place."""
    first = min(mesh.verts, key=lambda v: (matrix @ v.co - near).length_squared)
    found, waiting = {first}, [first]
    while waiting:
        for edge in waiting.pop().link_edges:
            for vert in edge.verts:
                if vert not in found:
                    found.add(vert)
                    waiting.append(vert)
    return found


def _chosen(obj, mesh, element, where):
    """The points, edges or faces that are meant."""
    matrix = obj.matrix_world
    where = dict(where)
    items = {'VERT': mesh.verts, 'EDGE': mesh.edges, 'FACE': mesh.faces}[element]
    if where.pop("selected", False):
        items = [item for item in items if item.select]
        where.setdefault("all", True)
    if where.pop("piece", False):
        if "near" not in where:
            raise ToolError("piece needs near, a point at the piece that is meant")
        whole = _piece(mesh, matrix, vector(where.pop("near"), "near"))
        where.pop("radius", None)
        items = [item for item in items if (item in whole if element == 'VERT' else item.verts[0] in whole)]
        where.setdefault("all", True)
    if element != 'FACE' and "facing" in where and mesh.faces:
        # A corner of a box looks askew itself. A point or an edge belongs to a side of the thing if one of its faces does.
        side = {key: where.pop(key) for key in ("facing", "angle") if key in where}
        sides = set(filter(_matcher({"angle": 20 if element == 'EDGE' else 45, **side}, 'FACE', matrix), mesh.faces))
        items = [item for item in items if any(face in sides for face in item.link_faces)]
        where.setdefault("all", True)
    part = None
    if "part" in where:
        if where["part"] not in obj.vertex_groups:
            raise ToolError("{:s} has no part called {!r}; its parts: {:s}".format(obj.name, where["part"], ", ".join(project.parts_of(obj)) or "none"))
        part = project.points_of(obj, where["part"])
    matches = _matcher(where, element, matrix, part)
    return [item for item in items if matches(item)]


def _around(verts, matrix, soft):
    """
    How much the points about a region go along, from 1 beside it to 0 at ``soft`` metres, measured along the surface: what is near only
    through the air, such as the other lip, stays.
    """
    far = {vert: 0.0 for vert in verts}
    if not soft:
        return {}
    places = {}

    def place(vert):
        if vert not in places:
            places[vert] = matrix @ vert.co
        return places[vert]
    waiting = [(0.0, vert.index, vert) for vert in verts if any(edge.other_vert(vert) not in far for edge in vert.link_edges)]
    heapq.heapify(waiting)
    while waiting:
        done, _index, vert = heapq.heappop(waiting)
        if done > far[vert]:
            continue
        for edge in vert.link_edges:
            other = edge.other_vert(vert)
            reach = done + (place(other) - place(vert)).length
            if reach < soft and reach < far.get(other, soft):
                far[other] = reach
                heapq.heappush(waiting, (reach, other.index, other))
    inside = set(verts)
    weights = {}
    for vert, reach in far.items():
        if vert not in inside:
            left = 1 - reach / soft
            weights[vert] = left * left * (3 - 2 * left)
    return weights


def _amount(args, what="amount"):
    if what not in args:
        raise ToolError("{:s} needs {:s}, in metres".format(args["do"], what))
    return float(args[what])


def _axis(args):
    if "axis" not in args:
        raise ToolError("{:s} needs axis: X, Y or Z".format(args["do"]))
    return 'XYZ'.index(args["axis"])


def _way(obj, args, verts, other):
    """Where one point of the region goes: a function from its index and place to its new place. ``other`` is for the far side of a mirrored change."""
    do, matrix = args["do"], obj.matrix_world
    places = [matrix @ v.co for v in verts]
    low, high = _extent(places)
    pivot = vector(args["pivot"], "pivot") if "pivot" in args else (low + high) / 2
    across, origin = matrix.col[0].to_3d().normalized(), matrix.translation

    def over(way):
        return way - 2 * way.dot(across) * across
    if other and "pivot" in args:
        pivot = origin + over(pivot - origin)
    if do == 'MOVE':
        by = vector(args["by"], "by") if "by" in args else None
        if by is None:
            raise ToolError("MOVE needs by, the way in x, y and z in metres")
        by = over(by) if other else by
        return lambda vert, place: place + by
    if do == 'RESIZE':
        size = high - low
        if "size" in args:
            wanted = vector(args["size"], "size")
            if any(w > 0 and s < 1e-9 for w, s in zip(wanted, size)):
                raise ToolError("the region is flat in a direction in which size asks for more; it measures {!s}".format(rounded(size)))
            scale = Vector(w / s if w > 0 else 1.0 for w, s in zip(wanted, size))
        elif "scale" in args:
            scale = vector(args["scale"], "scale")
        else:
            raise ToolError("RESIZE needs size, the wanted measures of the region in metres (0 leaves a side), or scale")
        return lambda vert, place: pivot + Vector(a * b for a, b in zip(place - pivot, scale))
    if do == 'TURN':
        if "rotate" not in args:
            raise ToolError("TURN needs rotate, [x, y, z] in degrees")
        turn = Euler([math.radians(a) for a in vector(args["rotate"], "rotate")]).to_matrix()
        if other:
            return lambda vert, place: pivot + over(turn @ over(place - pivot))
        return lambda vert, place: pivot + turn @ (place - pivot)
    if do == 'PUSH':
        amount, upright, region = _amount(args), matrix.to_3x3().inverted_safe().transposed(), set(verts)

        def pushed(vert, place):
            # The faces of the region move by the amount, each straight out: the top of a box goes up and does not get wider, and
            # where sides meet at a corner it has further to go.
            faces = [face for face in vert.link_faces if all(v in region for v in face.verts)] if vert in region else ()
            ways = []
            for face in faces or vert.link_faces:
                way = (upright @ face.normal).normalized()
                if not any(way.dot(known) > 0.9999 for known in ways):
                    ways.append(way)
            middle = sum(ways, Vector())
            if middle.length < 1e-6:
                return place + (upright @ vert.normal).normalized() * amount
            middle.normalize()
            return place + middle * amount / max(sum(middle.dot(way) for way in ways) / len(ways), 0.4)
        return pushed
    if do == 'FLATTEN':
        strength = min(max(float(args.get("strength", 1.0)), 0.0), 1.0)
        if "axis" in args:
            facing = Vector((0, 0, 0))
            facing[_axis(args)] = 1.0
            level = float(args["at"]) if "at" in args else sum((p.dot(facing) for p in places), 0.0) / len(places)
        else:
            facing = sum(((matrix.to_3x3().inverted_safe().transposed() @ v.normal).normalized() for v in verts), Vector())
            if facing.length < 1e-6:
                raise ToolError("the region faces every way at once; give axis, and at if the plane has to be at a certain place")
            facing.normalize()
            level = sum(p.dot(facing) for p in places) / len(places)
        return lambda vert, place: place + facing * (level - place.dot(facing)) * strength
    raise ToolError("unknown change")


def _smoothed(verts, weights, matrix, args):
    """Lumps go and the form stays: smoothing draws in, and the second half of each round gives that back."""
    strength, times = min(max(float(args.get("strength", 0.5)), 0.0), 1.0), min(max(int(args.get("times", 6)), 1), 60)
    share = {vert: 1.0 for vert in verts}
    share.update(weights)
    share = {vert: much for vert, much in share.items() if not vert.is_boundary}
    places = {vert: matrix @ vert.co for vert in share}
    for vert in share:
        for edge in vert.link_edges:
            other = edge.other_vert(vert)
            if other not in places:
                places[other] = matrix @ other.co
    for _ in range(times):
        for factor in (strength * 0.85, -strength * 0.87):
            moved = {}
            for vert, much in share.items():
                near = [places[edge.other_vert(vert)] for edge in vert.link_edges]
                moved[vert] = places[vert] + (sum(near, Vector()) / len(near) - places[vert]) * factor * much if near else places[vert]
            places.update(moved)
    return {vert: places[vert] for vert in share}


def _stretched(obj, mesh, args, verts):
    """Longer or shorter without anything being distorted: all beyond a plane moves on, or what lies between two planes is drawn out evenly."""
    axis, matrix = _axis(args), obj.matrix_world
    places = {vert: matrix @ vert.co for vert in verts}
    low, high = min(p[axis] for p in places.values()), max(p[axis] for p in places.values())
    if "size" in args and "amount" not in args:
        wanted = args["size"][axis] if isinstance(args["size"], (list, tuple)) else float(args["size"])
        if wanted <= 0:
            raise ToolError("STRETCH needs amount, or size with the wanted measure along {:s}".format(args["axis"]))
        amount = wanted - (high - low)
    else:
        amount = _amount(args)
    first = float(args.get("at", (low + high) / 2))
    last = float(args.get("to", first))
    first, last = min(first, last), max(first, last)
    if not low - 1e-6 <= first <= high + 1e-6 or not low - 1e-6 <= last <= high + 1e-6:
        raise ToolError("at (and to) have to lie within the shape, which reaches from {:s} {:s} to {:s}".format(args["axis"].lower(), figure(low), figure(high)))
    if last - first + min(amount, 0) < 0 and last > first:
        raise ToolError("there is only {:s} m between the two planes to take away".format(figure(last - first)))
    if first == last and amount < 0:
        room = first - max((p[axis] for p in places.values() if p[axis] < first - 1e-7), default=low)
        ahead = min((p[axis] for p in places.values() if p[axis] >= first - 1e-7), default=high) - first
        if -amount > room + ahead + 1e-6:
            raise ToolError("only {:s} m can be taken away at {:s} {:s} before it runs into other points: choose a place in the middle of a long even part, or give at and to".format(
                figure(room + ahead), args["axis"].lower(), figure(first)))
    downwards = args.get("side") == 'MIN'
    found = {}
    for vert, place in places.items():
        value = place[axis]
        share = (1.0 if value >= first - 1e-7 else 0.0) if first == last else min(max((value - first) / (last - first), 0.0), 1.0)
        share = share - 1.0 if downwards else share
        if abs(share * amount) > 1e-12:
            place = place.copy()
            place[axis] += share * amount
            found[vert] = place
    if not found:
        raise ToolError("nothing lies beyond {:s} {:s}".format(args["axis"].lower(), figure(first)))
    return found, amount


def _counted(mesh):
    return {"open edges": sum(edge.is_boundary for edge in mesh.edges), "tangled edges": sum(len(edge.link_faces) > 2 or not edge.link_faces for edge in mesh.edges),
            "faces": len(mesh.faces), "points": len(mesh.verts)}


def _moved(obj, mesh, args):
    """Take the points of the region to their new places. Returns ``{point: how it moved}`` and the points of the region itself."""
    matrix, inverse = obj.matrix_world, obj.matrix_world.inverted_safe()
    where, do = _asked(args), args["do"]
    if do == 'STRETCH':
        verts = _chosen(obj, mesh, 'VERT', where) if where else list(mesh.verts)
        if not verts:
            raise ToolError("no point of {:s} is there".format(obj.name))
        targets, amount = _stretched(obj, mesh, args, verts)
        inside = set(targets)
        args["amount"] = amount
    else:
        if where is None:
            raise ToolError("say which region is meant: part, near with radius, box_min and box_max, facing, piece with near, indices, selected or all")
        soft = max(float(args.get("soft", 0.0)), 0.0) if do != 'HEAL' else 0.0
        sides = [(where, False)] + ([(_mirrored(obj, where), True)] if args.get("mirror") else [])
        ways, inside = [], set()
        for described, other in sides:
            verts = _chosen(obj, mesh, 'VERT', described)
            if not verts:
                raise ToolError("no point of {:s} is there{:s}; read_mesh with points finds places on its surface".format(obj.name, " on the other side" if other else ""))
            weights = _around(verts, matrix, soft)
            inside.update(verts)
            if do == 'HEAL':
                continue
            if do == 'SMOOTH':
                ways.append(({**weights, **dict.fromkeys(verts, 1.0)}, _smoothed(verts, weights, matrix, args)))
                continue
            way = _way(obj, args, verts, other)
            shares = {**weights, **dict.fromkeys(verts, 1.0)}
            goes = {}
            for vert, share in shares.items():
                place = matrix @ vert.co
                goes[vert] = place + (way(vert, place) - place) * share
            ways.append((shares, goes))
        targets = {}
        for shares, goes in ways:
            for vert, place in goes.items():
                if vert in targets:  # In the middle, where both sides reach: what they agree on, once.
                    before, had = targets[vert]
                    share = shares.get(vert, 1.0)
                    targets[vert] = (before * had + place * share) / max(had + share, 1e-9), max(had, share)
                else:
                    targets[vert] = place, shares.get(vert, 1.0)
        targets = {vert: place for vert, (place, _share) in targets.items()}
        if do == 'HEAL':
            mesh.verts.ensure_lookup_table()
            chosen = np.zeros(len(mesh.verts), bool)
            chosen[[vert.index for vert in inside]] = True
            numbers, where_, move, height = healing.faired(obj, chosen)
            amount = min(max(float(args.get("strength", 1.0)), 0.0), 1.0)
            # Only those that really move: far from the middle of the scene, writing a point back as it was still rounds it.
            targets = {mesh.verts[i]: Vector(place + way * amount) for i, place, way in zip(numbers.tolist(), where_, move)
                       if np.abs(way * amount).max() > 5e-7 * max(1.0, float(np.abs(place).max()))}
            args["_healed"] = chosen, float(np.percentile(np.abs(height), 99)) if len(height) else 0.0
    faces = {face for vert in targets for face in vert.link_faces}
    faced = {face: face.normal.copy() for face in faces}
    layers = list(mesh.verts.layers.shape.values())
    far = {}
    for vert, place in targets.items():
        new = inverse @ place
        change = new - vert.co
        far[vert] = (place - matrix @ vert.co).length
        for layer in layers:  # Expressions go along.
            vert[layer] = vert[layer] + change
        vert.co = new
    for face in faces:
        face.normal_update()
    turned = [face for face, before in faced.items() if before.length > 0.5 and face.normal.length > 0.5 and before.dot(face.normal) < -0.2]
    if do not in {'TURN', 'HEAL'} and len(turned) > max(2, len(faces) // 200):
        raise ToolError("not done: {:d} faces would turn over, because that is too far for the room there. Make it smaller, choose a larger region, or give soft, so that the "
                        "surface around it goes along".format(len(turned)))
    return far, inside


def _worked(obj, mesh, args):
    """What changes the faces themselves. Returns ``(sentence, the points that were there and belong to the region)``."""
    do, where, matrix = args["do"], _asked(args), obj.matrix_world
    if do == 'LINE':
        axis, at = _axis(args), args.get("at")
        if at is None:
            raise ToolError("LINE needs at, the place along {:s}".format(args["axis"]))
        faces = _chosen(obj, mesh, 'FACE', where) if where else list(mesh.faces)
        normal, point = Vector((0, 0, 0)), Vector((0, 0, 0))
        normal[axis], point[axis] = 1.0, float(at)
        inverse = matrix.inverted_safe()
        geometry = [*{v for f in faces for v in f.verts}, *{e for f in faces for e in f.edges}, *faces]
        made = bmesh.ops.bisect_plane(mesh, geom=geometry, plane_co=inverse @ point, plane_no=(matrix.to_3x3().transposed() @ normal).normalized(), dist=1e-6)["geom_cut"]
        edges = [item for item in made if isinstance(item, bmesh.types.BMEdge)]
        if not edges:
            raise ToolError("the shape does not cross {:s} {:s}".format(args["axis"].lower(), figure(at)))
        return "a line of {:d} edges now goes round at {:s} {:s}; the form is the same".format(len(edges), args["axis"].lower(), figure(at)), set()
    if where is None:
        raise ToolError("say which region is meant: part, near with radius, box_min and box_max, facing, piece with near, indices, selected or all")
    kind = 'EDGE' if do in {'ROUND', 'CREASE', 'FILL'} else 'FACE'
    sides = [set(_chosen(obj, mesh, kind, where))]
    if args.get("mirror"):
        sides.append(set(_chosen(obj, mesh, kind, _mirrored(obj, where))) - sides[0])
    items = set().union(*sides)
    if do in {'ROUND', 'CREASE'}:
        # Only real edges: what lies flat has nothing to be rounded.
        limit = math.radians(float(args.get("sharper_than", 30)))
        items = {edge for edge in items if len(edge.link_faces) == 2 and edge.calc_face_angle(0.0) >= limit or edge.is_boundary and do == 'CREASE'}
    elif do == 'FILL':
        items = {edge for edge in items if edge.is_boundary}
    if not items:
        raise ToolError("no {:s} of {:s} is there".format({'ROUND': "sharp edge", 'CREASE': "sharp edge", 'FILL': "open edge"}.get(do, "face"), obj.name))
    touched = {vert for item in items for vert in item.verts}
    size = max(obj.dimensions) or 1.0
    if do == 'ROUND':
        amount, segments = _amount(args), min(max(int(args.get("segments", 3)), 1), 24)
        shortest = min(edge.calc_length() for edge in items) * max(abs(v) for v in matrix.to_scale())
        scale = sum(abs(v) for v in matrix.to_scale()) / 3
        made = bmesh.ops.bevel(mesh, geom=[*items, *touched], offset=amount / scale, offset_type='OFFSET', segments=segments, profile=0.5, affect='EDGES', clamp_overlap=True, material=-1)
        for face in made["faces"]:
            face.smooth = segments > 1
        return "rounded {:d} edges by {:s} m with {:d} steps{:s}".format(
            len(items), figure(amount), segments, " (as far as there was room: the shortest is {:s} m long)".format(figure(shortest)) if amount * 2 > shortest else ""), touched
    if do == 'CREASE':
        layer = mesh.edges.layers.float.get("crease_edge") or mesh.edges.layers.float.new("crease_edge")
        much = min(max(float(args.get("strength", 1.0)), 0.0), 1.0)
        for edge in items:
            edge[layer] = much
        return "{:d} edges now keep {:d}% of their sharpness when the form is smoothed with SUBSURF".format(len(items), round(much * 100)), touched
    if do == 'FILL':
        made = bmesh.ops.holes_fill(mesh, edges=list(items), sides=0)["faces"]
        if not made:
            raise ToolError("the open edges there do not go round, so there is nothing to close")
        bmesh.ops.recalc_face_normals(mesh, faces=made + [f for face in made for e in face.edges for f in e.link_faces if f not in made])
        return "closed {:d} openings".format(len(made)), touched
    if do == 'DELETE':
        inner = {vert for vert in touched if all(face in items for face in vert.link_faces)}
        bmesh.ops.delete(mesh, geom=list(items), context='FACES')
        return "took {:d} faces away, which leaves an opening there".format(len(items)), inner
    if do == 'INSET':
        amount, scale = _amount(args), sum(abs(v) for v in matrix.to_scale()) / 3
        bmesh.ops.inset_region(mesh, faces=list(items), thickness=amount / scale, depth=float(args.get("depth", 0.0)) / scale, use_even_offset=True, use_boundary=True)
        return "drew {:d} faces in by {:s} m{:s}".format(len(items), figure(amount), " and {:s} by {:s} m".format(
            "out" if args["depth"] > 0 else "down", figure(abs(args["depth"]))) if args.get("depth") else ""), touched
    if do == 'EXTRUDE':
        inverse, upright = matrix.to_3x3().inverted_safe(), matrix.to_3x3().inverted_safe().transposed()
        said, inner = "", {vert for vert in touched if all(face in items for face in vert.link_faces)}
        for number, faces in enumerate(side for side in sides if side):
            facing = sum(((upright @ face.normal).normalized() * face.calc_area() for face in faces), Vector())
            if "by" in args:
                way = vector(args["by"], "by")
                if number:
                    across = matrix.col[0].to_3d().normalized()
                    way = way - 2 * way.dot(across) * across
            elif facing.length < 1e-9:
                raise ToolError("the region faces every way at once; give by, the way in x, y and z")
            else:
                way = facing.normalized() * _amount(args)
            made = bmesh.ops.extrude_face_region(mesh, geom=list(faces))["geom"]
            bmesh.ops.delete(mesh, geom=[face for face in faces if face.is_valid], context='FACES')
            bmesh.ops.translate(mesh, verts=[item for item in made if isinstance(item, bmesh.types.BMVert)], vec=inverse @ way)
            said = "drew {:d} faces out by {!s} m".format(len(items), rounded(way))
        return said, inner
    raise ToolError("unknown change")


def _detached(obj, args):
    """Make a region a thing of its own, at the same place and with the same surface."""
    title = args.get("new_name") or "{:s} piece".format(obj.name)
    where = _asked(args)
    if where is None:
        raise ToolError("say which region is to become a thing of its own")
    if obj.mode != 'OBJECT':
        with in_viewport():
            stages.make_active(bpy.context, obj)
            stages.set_mode('OBJECT')
    data = obj.data.copy()
    with _open(obj) as mesh:
        chosen = {face.index for face in _chosen(obj, mesh, 'FACE', where)}
        count = len(mesh.faces)
    if not chosen or len(chosen) == count:
        raise ToolError("no face of {:s} is there".format(obj.name) if not chosen else "that is all of {:s}".format(obj.name))
    for target, keep in ((data, chosen), (obj.data, set(range(count)) - chosen)):
        mesh = bmesh.new()
        mesh.from_mesh(target)
        mesh.faces.ensure_lookup_table()
        bmesh.ops.delete(mesh, geom=[face for face in mesh.faces if face.index not in keep], context='FACES')
        mesh.to_mesh(target)
        mesh.free()
        target.update()
    other = obj.copy()
    other.name, other.data = title, data
    data.name = other.name
    for collection in obj.users_collection:
        collection.objects.link(other)
    return "{:d} faces of {:s} are now {:s}, at the same place; both are open where they were cut (FILL closes that)".format(len(chosen), obj.name, one_line(other.name))


def _taken_along(obj, before, after):
    """What is fixed to the surface, such as the eyes in a head, goes where the surface around it went. Returns the names of what moved."""
    names = []
    for child in obj.children:
        if child.type != 'MESH' or not child.data.vertices:
            continue
        corners = [child.matrix_world @ Vector(corner) for corner in child.bound_box]
        middle = sum(corners, Vector()) / 8
        reach = max((corner - middle).length for corner in corners)
        near = np.flatnonzero(((before - np.array(middle)) ** 2).sum(axis=1) < (reach * 1.3) ** 2)
        if len(near) < 8:
            continue
        old, new = before[near], after[near]
        if (np.abs(new - old).max(axis=1) > 1e-7).mean() < 0.25:
            continue  # Only a small patch near it changed: it stays, as a shirt does when a face is worked on.
        from_, to = old.mean(axis=0), new.mean(axis=0)
        left, _sizes, right = np.linalg.svd((old - from_).T @ (new - to))
        turn = right.T @ np.diag((1, 1, np.sign(np.linalg.det(right.T @ left.T)))) @ left.T
        if np.abs((old - from_) @ turn.T + to - new).max() > reach * 0.25:
            continue  # The surface was bent there, and did not go as one.
        rigid = Matrix(turn.tolist()).to_4x4()
        rigid.translation = Vector(to) - rigid.to_3x3() @ Vector(from_)
        child.matrix_world = rigid @ child.matrix_world
        names.append(child.name)
    return names


def edit_part(args):
    """The tool ``edit_part``."""
    obj = find_mesh(args["name"])
    args = dict(args)
    do = args["do"]
    if len(obj.data.vertices) > _MOST:
        raise ToolError("{:s} has too many points for this".format(obj.name))
    if obj.data.shape_keys is not None and do not in MOVES:
        raise ToolError("{:s} has expressions, which would be lost if its faces changed; {:s} go".format(obj.name, ", ".join(MOVES)))
    bpy.context.view_layer.update()
    if obj.data.users > 1 and not args.get("all_copies"):
        obj.data = obj.data.copy()  # Only this one was named.
    if do == 'DETACH':
        return _detached(obj, args)
    if obj.mode != 'OBJECT':  # Written only when all is well, which is not so in edit mode. What is selected stays so.
        with in_viewport():
            stages.make_active(bpy.context, obj)
            stages.set_mode('OBJECT')
    matrix = obj.matrix_world.copy()
    with _open(obj, write=True) as mesh:
        before = _counted(mesh)
        places = {vert: tuple(matrix @ vert.co) for vert in mesh.verts}
        was = _extent([Vector(place) for place in places.values()])
        if do in MOVES:
            far, inside = _moved(obj, mesh, args)
            if max(far.values(), default=0.0) < 1e-9 and do != 'HEAL':
                raise ToolError("nothing would move: the region is as asked already")
            region = [matrix @ vert.co for vert in inside]
            text = "{:s} {:d} points{:s}; the furthest went {:s} m. The region now spans {:s}".format(
                {'MOVE': "moved", 'RESIZE': "resized", 'TURN': "turned", 'PUSH': "pushed", 'STRETCH': "moved on", 'FLATTEN': "levelled", 'SMOOTH': "smoothed", 'HEAL': "evened out"}[do], len(inside),
                " and {:d} around them by less".format(len(far) - len(set(far) & inside)) if len(far) > len(inside) else "", figure(max(far.values(), default=0.0)), _span(region))
            touched = {vert for vert, way in far.items() if way > 1e-9}
        else:
            text, touched = _worked(obj, mesh, args)
            mesh.normal_update()
        after = _counted(mesh)
        if after["tangled edges"] > before["tangled edges"]:
            raise ToolError("not done: it would leave {:d} edges tangled. Choose the region or the amount differently".format(after["tangled edges"] - before["tangled edges"]))
        # What was not meant has to be where it was.
        others = [vert for vert in places if vert not in touched]
        strayed = sum(1 for vert in others if vert.is_valid and (matrix @ vert.co - Vector(places[vert])).length > 1e-7 * max(1.0, Vector(places[vert]).length))
        gone = sum(1 for vert in others if not vert.is_valid)
        if strayed:
            raise ToolError("not done: {:d} points outside the region would have moved".format(strayed))
        now = _extent([matrix @ vert.co for vert in mesh.verts])
        along = []
        if do in MOVES and do != 'HEAL' and any(child.type == 'MESH' for child in obj.children):
            along = np.array(list(places.values())), np.array([matrix @ vert.co for vert in places])
        opened = after["open edges"] - before["open edges"]
    along = _taken_along(obj, *along) if along else ()
    if along:
        text += ". {:s} went along".format(" and ".join(along))
    if do == 'HEAL':
        chosen, was_off = args["_healed"]
        text += ". Unevenness there: {:.2f} mm before, {:s} now".format(was_off * 1000, healing.measured(obj, chosen))
        if args.get("skin", True):
            drawn = healing.soften_relief(obj, chosen, min(max(float(args.get("strength", 1.0)), 0.0), 1.0))
            if drawn:
                text += ". The fine lines that {:s} draws on the surface were taken away there too (skin false leaves them)".format(" and ".join(drawn))
    text += ". Outside it all {:d} points are exactly where they were".format(len(others) - gone)
    if gone:
        text += ", except {:d} that were merged into the new faces".format(gone)
    text += ". Size of {:s}: {!s}, before {!s}".format(obj.name, rounded(now[1] - now[0]), rounded(was[1] - was[0]))
    if after["faces"] != before["faces"]:
        text += "; faces {:d}, before {:d}".format(after["faces"], before["faces"])
    if opened > 0 and do != 'DELETE':
        text += ". WARNING: {:d} more open edges than before".format(opened)
    elif opened < 0:
        text += "; {:d} fewer open edges".format(-opened)
    return text
