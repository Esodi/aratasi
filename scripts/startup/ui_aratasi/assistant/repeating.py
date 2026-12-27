# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The same part again and again: windows of a tower, links of a chain, bricks, bolts, trees on a hill. Complex things
are mostly made of few parts repeated at exact places, and a model should not have to place each one.
"""

import json
import math

import bpy
import numpy
from mathutils import Euler, Matrix, Vector
from mathutils.kdtree import KDTree

from .. import copies, desk, lighting, motion, stages
from . import plan
from .base import FIRST, ToolError, figure, find, find_mesh, one_line, rounded, set_out, touch, vector

HOW = ('FACE', 'LINE', 'GRID', 'CIRCLE', 'CURVE', 'SCATTER', 'PLACES')
# Which way each side looks, and how far a module made for the front is turned to look the same way.
_SIDES = {'FRONT': ((0, -1), 0.0), 'RIGHT': ((1, 0), 90.0), 'BACK': ((0, 1), 180.0), 'LEFT': ((-1, 0), -90.0)}
SIDES = (*_SIDES, 'TOP', 'ALL')
_FILLED = "aratasi_filled"  # On copies: the object they are on, how they are set out there, and what they are copies of.
_MODULE = "aratasi_module"  # On copies all over a side: where the module was made and where the first one is now.
_SEPARATE = 400  # More copies than this are shown by one object.
_MOST = 200_000


def _line(points, count, where=""):
    """``count`` places spread evenly over a line through ``points``, and which way the line runs at each."""
    points = numpy.asarray(points, numpy.float64)
    steps = numpy.linalg.norm(numpy.diff(points, axis=0), axis=1)
    keep = numpy.concatenate([[True], steps > 0])
    points, steps = points[keep], steps[steps > 0]
    if len(points) < 2:
        raise ToolError("{:s} needs at least two different points".format(where or "the line"))
    along = numpy.concatenate([[0.0], numpy.cumsum(steps)])
    closed = numpy.allclose(points[0], points[-1], atol=along[-1] * 1e-6)
    at = numpy.linspace(0.0, along[-1], count, endpoint=not closed) if count > 1 else numpy.array([along[-1] / 2])
    places = numpy.stack([numpy.interp(at, along, points[:, i]) for i in range(3)], axis=1)
    piece = numpy.clip(numpy.searchsorted(along, at, side='right') - 1, 0, len(steps) - 1)
    return places, (points[1:] - points[:-1])[piece] / steps[piece, None], along[-1]


def _curve_points(name):
    obj = find(name)
    if obj.type not in {'CURVE', 'MESH', 'CURVES'}:
        raise ToolError("{:s} is not a curve".format(one_line(obj.name)))
    if obj.type == 'CURVE':
        found = []
        shown = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
        curves = shown.curves
        if curves is not None and len(curves.points):
            curve = curves.curves[0]
            for spline in obj.data.splines[:1]:
                if spline.type == 'BEZIER':
                    from mathutils.geometry import interpolate_bezier
                    knots = list(spline.bezier_points)
                    pairs = list(zip(knots, knots[1:] + (knots[:1] if spline.use_cyclic_u else [])))
                    for a, b in pairs:
                        found += interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, 33)[:-1]
                    found.append(pairs[-1][1].co if pairs else knots[0].co)
                else:
                    found += [Vector(p.position) for p in curve.points] + ([Vector(curve.points[0].position)] if spline.use_cyclic_u else [])
        if len(found) < 2:
            found = [p.co.to_3d() for spline in obj.data.splines[:1] for p in (spline.bezier_points or spline.points)]
        return [obj.matrix_world @ p for p in found]
    raise ToolError("{:s} is not a curve; give points instead".format(one_line(obj.name)))


def _scattered(args, count, chance, size):
    """Places all over the surface of something, no two nearer than ``apart``, and which way the surface faces there."""
    ground = find_mesh(args["on"]) if args.get("on") else None
    if ground is None:
        raise ToolError("SCATTER needs on: the mesh to scatter over")
    shown = ground.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = shown.to_mesh()
    try:
        mesh.calc_loop_triangles()
        corners = numpy.empty(len(mesh.loop_triangles) * 3, numpy.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
        points = numpy.empty(len(mesh.vertices) * 3, numpy.float32)
        mesh.vertices.foreach_get("co", points)
    finally:
        shown.to_mesh_clear()
    matrix = numpy.array(ground.matrix_world, numpy.float64)
    a, b, c = (points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3])[corners].reshape(-1, 3, 3).transpose(1, 0, 2)
    normal = numpy.cross(b - a, c - a)
    area = numpy.linalg.norm(normal, axis=1)
    if args.get("upright", True):
        area = numpy.where(normal[:, 2] > area * 0.2, area, 0.0)  # Trees stand on hills and not on cliffs or under them.
    if not area.sum() > 0:
        raise ToolError("{:s} has no surface that faces upwards; give upright false for all sides".format(one_line(ground.name)))
    apart = args.get("apart", size)
    tries = min(count * 12, 1_500_000)
    which = chance.choice(len(area), tries, p=area / area.sum())
    u, v = chance.random(tries), chance.random(tries)
    over = u + v > 1
    u[over], v[over] = 1 - u[over], 1 - v[over]
    found = a[which] + (b - a)[which] * u[:, None] + (c - a)[which] * v[:, None]
    kept = []
    if apart > 0:
        cells = {}
        for index, (place, cell) in enumerate(zip(found.tolist(), numpy.floor(found / apart).astype(numpy.int64).tolist())):
            x, y, z = cell
            if all(math.dist(place, other) >= apart for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)
                   for other in cells.get((x + i, y + j, z + k), ())):
                cells.setdefault((x, y, z), []).append(place)
                kept.append(index)
                if len(kept) == count:
                    break
    else:
        kept = list(range(count))
    facing = normal[which[kept]] / numpy.linalg.norm(normal[which[kept]], axis=1)[:, None]
    return found[kept], facing


def _filled(args, low, high, start):
    """
    Places all over a side of something, evenly: as much room at the edges as between two. ``low`` and ``high`` are the
    corners of the module, which looks to the front. Returns places, turns and what to say.
    """
    if not args.get("on"):
        raise ToolError("FACE needs on: the object whose side is to be filled")
    ground = find(args["on"])
    a, b = motion._bounds(ground)
    side, counts = args.get("side", 'FRONT'), [int(n) for n in args.get("counts") or ()]
    if len(counts) == 3:  # Written as for a grid.
        counts = [counts[0], counts[2] if side != 'TOP' and counts[1] == 1 else counts[1]]
    if len(counts) == 1 or not counts and args.get("count"):
        raise ToolError("counts needs two numbers for a side: [columns, rows], how many beside each other and how many above each other, such as "
                        "[{0:d}, 1] for a single row. Without counts the side is filled with as many as fit".format(counts[0] if counts else args["count"]))
    own, margin = high - low, args.get("margin", 0.0)
    places, turns, said = [], [], []
    for name in _SIDES if side == 'ALL' else (side,):
        if name == 'TOP':
            across, up, deep = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
            wide, tall, own_wide, own_tall, turn = b.x - a.x, b.y - a.y, own.x, own.y, 0.0
        else:
            (x, y), turn = _SIDES[name]
            deep, up = Vector((x, y, 0)), Vector((0, 0, 1))
            across = up.cross(deep)
            wide, tall, own_wide, own_tall = (b - a).dot(Vector(map(abs, across))), b.z - a.z, own.x, own.z
        # What the lowest row leaves free: a ground floor, a base or a plinth.
        ground_floor = args.get("above", 0.0) if name != 'TOP' else 0.0
        wide, tall = wide - 2 * margin, tall - 2 * margin - ground_floor
        if counts:
            columns, rows = counts
        else:
            step = args.get("step") or (own.x * 1.25, 0, own.z * 1.25)
            pitch = [abs(step[0]) or own_wide * 1.25, abs(step[1] if name == 'TOP' else step[2]) or own_tall * 1.25]
            columns, rows = int(wide / pitch[0]), int(tall / pitch[1])
        if columns < 1 or rows < 1 or columns * rows > _MOST:
            raise ToolError("counts are [columns, rows], each at least 1 and together at most {:d}".format(_MOST))
        gaps = (wide - columns * own_wide) / (columns + 1), (tall - rows * own_tall) / (rows + 1)
        if min(gaps) < -1e-6 * max(wide, tall, 0):
            raise ToolError("{:d} columns and {:d} rows of {:s} by {:s} m do not fit on the {:s}, which is {:s} by {:s} m{:s}. At most {:d} "
                            "columns and {:d} rows do".format(columns, rows, figure(own_wide), figure(own_tall), name.lower(), figure(wide), figure(tall),
                                                              " inside the margin" if margin or ground_floor else "", max(int(wide / own_wide), 0), max(int(tall / own_tall), 0)))
        # The middle of the face, and of the module seen from its own point.
        middle = (a + b) / 2 + deep * ((b - a).dot(Vector(map(abs, deep))) / 2) + up * (ground_floor / 2)
        shift = (low + high) / 2 - Vector(start)
        turned = Matrix.Rotation(math.radians(turn), 3, 'Z')
        if name == 'TOP':
            out = own.z / 2
        elif "into" in args:
            out = own.y / 2 - args["into"]
        else:  # Thin things are let in by half, deep ones such as balconies stand out from the wall.
            out = 0.0 if own.y <= min(own.x, own.z) / 2 else own.y * 0.49
        for row in range(rows):
            for column in range(columns):
                at = middle + across * ((column - (columns - 1) / 2) * (own_wide + gaps[0])) + up * (
                    (row - (rows - 1) / 2) * (own_tall + gaps[1])) + deep * out
                places.append(at - turned @ shift)
                turns.append((0.0, 0.0, math.radians(turn)))
        said.append("{:d} columns and {:d} rows on the {:s}, {:s} m apart sideways and {:s} m {:s}".format(
            columns, rows, name.lower() + {'FRONT': " (which looks to -y)", 'BACK': " (which looks to +y)"}.get(name, ""), figure(gaps[0]), figure(gaps[1]), "the other way" if name == 'TOP' else "up"))
    if side != 'TOP':
        said.append("each reaches {:s} m into the wall and {:s} m out of it".format(figure(max(own.y / 2 - out, 0.0)), figure(max(own.y / 2 + out, 0.0))))
    return numpy.array(places, numpy.float64), numpy.array(turns, numpy.float64), "; ".join(said)


def again(folder):
    """How to change where the copies in ``folder`` are, all of them at once."""
    on, way = str(folder.get(_FILLED, "")).split("\n")[:2] if "\n" in str(folder.get(_FILLED, "")) else ("", "")
    first = str(folder[FIRST]).split("\n")
    how = way.split(" ")[0] or "the same how"
    if how == 'CIRCLE':
        around = _middle_of(json.loads(way[len("CIRCLE "):]), first)
        more = "how CIRCLE, count {:d} and {:s}".format(
            len(folder.objects) // len(first),
            "on {:s} without radius and centre, which sets each of them half into its edge, or with another radius".format(one_line(around.name)) if around
            else "on, the name of what they go around, or another radius")
    elif on and how in SIDES:
        more = "how FACE, on {:s}, side {:s} and other counts, margin or into, or above, the metres to leave free under the lowest row".format(
            one_line(on), how)
    else:
        more = "{:s} and other numbers".format("how " + how if way else how)
    return "call repeat again with names [{:s}], {:s}. The new ones take the place of these".format(
        ", ".join('"' + one_line(name) + '"' for name in first[:6]), more)


def _middle_of(centre, names):
    """What the things called ``names`` go around in a circle: the widest thing whose middle is there, and that they are not on top of."""
    scene, found = bpy.context.scene, []
    going = [scene.objects[name] for name in names if name in scene.objects]
    far = max((math.hypot(*(thing.matrix_world.translation[i] - centre[i] for i in (0, 1))) for thing in going), default=0.0)
    for obj in scene.objects:
        if obj.type != 'MESH' or obj in going or copies.TAG in obj or lighting.FLOOR_TAG in obj or set_out(obj) is not None:
            continue
        low, high = motion._bounds(obj)
        wide = max(high.x - low.x, high.y - low.y)
        if wide / 2 < far * 1.02 and math.hypot((low.x + high.x) / 2 - centre[0], (low.y + high.y) / 2 - centre[1]) < 0.02 * wide:
            found.append((wide, obj))
    return max(found, key=lambda one: one[0])[1] if found else None


def in_line(obj, args):
    """
    Before one of many copies is moved by itself: small models straighten a row by pushing at each of its members, and
    ruin it. The first one may be moved, because it takes the others along.
    """
    folder = set_out(obj)
    if folder is None or len(folder.objects) < 3 or args.get("alone"):
        return
    said = "{:s} is one of the {:d} in {:s}, which were set out evenly, and {{:s}}. To change where all of them are, {:s}. Or move all of them by " \
        "the same with update_object, name \"{:s}\" and move_by".format(one_line(obj.name), len(folder.objects), one_line(folder.name), again(folder),
                                                                       one_line(folder.name))
    if obj.name in str(folder[FIRST]).split("\n"):
        return  # The others go along, see follow().
    raise ToolError(said.format("would be out of line") + ". If the person wants only this one somewhere else, give alone true")


def company(obj, args):
    """What goes along when ``obj``, the first of many copies, is moved, turned or resized: its copies, or what shows them."""
    if args.get("alone"):
        return []
    folder = set_out(obj)
    if folder is not None:
        return [other for other in folder.objects if other.name.startswith(obj.name + ".") and other.name[len(obj.name) + 1:].isdigit()]
    return copies.shown_by(obj)


def follow(others, before, obj):
    """Do to ``others`` what was done to ``obj``, which stood at ``before``. Returns what to say."""
    bpy.context.view_layer.update()
    after = obj.matrix_world.copy()
    if not others or after == before or abs(before.determinant()) < 1e-30:
        return ""
    step = after.translation - before.translation
    only_moved = all(abs(a - b) < 1e-7 for one, two in zip(before.to_3x3(), after.to_3x3()) for a, b in zip(one, two))
    done, number = before.inverted() @ after, 0
    for other in others:
        # Around a circle or along a curve each goes its own way, outwards for example. In rows all go the same way.
        turning = str((other if copies.TAG in other else set_out(other)).get(_FILLED, "\n")).split("\n")[1].startswith(("CIRCLE", "CURVE"))
        if copies.TAG in other:
            number += other[copies.TAG]
            shown = copies.sources(other)
            if only_moved and not turning and len(shown) == 1:
                other.location += step
            else:
                copies.change(other, obj, done)
        else:
            number += 1
            if only_moved and not turning:
                other.matrix_world = Matrix.Translation(step) @ other.matrix_world
            else:
                other.matrix_world = other.matrix_world @ done
        desk.now().along.add(other.name)
    bpy.context.view_layer.update()
    return ". Its {:d} copies went along".format(number)


def _beside(things):
    """Said when a part of a module would fit into another one, as a pane into its frame, but is not there."""
    boxes = [(thing.name, *motion._bounds(thing)) for thing in things]
    for name, low, high in boxes:
        for other, start, end in boxes:
            size, room = high - low, end - start
            if other == name or not (size.x < room.x and size.z < room.z and size.x * size.z > 0.4 * room.x * room.z):
                continue
            out = ["{:s} m {:s}".format(figure(away), where) for away, where in (
                (start.z - low.z, "too low"), (high.z - end.z, "too high"), (start.x - low.x, "too far left"), (high.x - end.x, "too far right"),
                (low.y - end.y + min(size.y, room.y), "behind it, in the wall")) if away > 0.01 * max(room)]
            if out:
                return ". WARNING: {0:s} would fit into {1:s}, but is not there: it is {2:s}. If it belongs into it, call place with name {0:s}, against " \
                    "{1:s} and mine CENTER, theirs CENTER for x, y and z, and then repeat both again".format(one_line(name), one_line(other), " and ".join(out))
    return ""


def _apart(box, other):
    """How far the middles of two boxes are from each other, or None if the boxes do not touch."""
    near = 0.02 * max(Vector(other[1]) - Vector(other[0]))
    if any(box[0][i] > other[1][i] + near or other[0][i] > box[1][i] + near for i in range(3)):
        return None
    return ((Vector(box[0]) + Vector(box[1])) - (Vector(other[0]) + Vector(other[1]))).length / 2


def _module(things, args):
    """
    The frames of windows are repeated first and the panes afterwards, or only the frames again: then the two do not line
    up any more, because each is spread by its own size. What was made as one module stays one: whatever stands in the
    module that filled this side before goes along. Returns ``(things, args, what to say)``.
    """
    scene = bpy.context.scene
    on, side = find(args["on"]).name if args.get("on") else "", args.get("side", 'FRONT')
    for holder in [*scene.collection.children_recursive, *scene.objects]:
        if not holder.get(_MODULE):
            continue
        where, looks, *names = str(holder[_FILLED]).split("\n")
        if (where, looks) != (on, side) or copies.TAG not in holder and all(obj.name in names for obj in holder.objects):
            continue  # Somewhere else, or its copies were deleted since.
        old = json.loads(holder[_MODULE])
        known = [scene.objects[name] for name in names if name in scene.objects]
        again = any(thing.name in names for thing in things)
        late, inside, move = [], [], Matrix(old["move"])
        for thing in things:
            if thing.name in names:
                continue
            box = motion._bounds(thing)
            before, now = _apart(box, old["before"]), _apart(box, old["now"])
            if before is None and now is None:
                continue
            late.append(thing)
            if any(all(piece[0][i] - near <= box[0][i] and box[1][i] <= piece[1][i] + near for i in (0, 2)) for piece in (old["before"], old["now"])
                   for near in [0.02 * max(Vector(piece[1]) - Vector(piece[0]))]):
                inside.append(thing)
            if now is None or before is not None and before < now:  # It is still where the module was made.
                thing.matrix_world = move @ thing.matrix_world
        # What stands in a frame belongs to that frame, whatever numbers were given for it.
        same = not args.get("counts") or list(args["counts"]) == old["counts"] or len(inside) == len(things)
        other = "" if again or not args.get("counts") or list(args["counts"]) == old["counts"] or not old["counts"] else (
            ", {!s} and not {!s}. For places of its own, move {:s} away from {:s} first".format(
                old["counts"], list(args["counts"]), one_line(things[0].name), one_line(names[0])))
        if not known or not again and not (same and len(late) == len(things)):
            continue
        if not again:
            args = {**{key: value for key, value in args.items() if key not in {"margin", "into", "above"}}, **old["args"], "counts": old["counts"]}
        bpy.context.view_layer.update()
        others = [thing for thing in known if thing not in things]
        desk.now().along.update(thing.name for thing in others)
        said = ". {:s} and {:s} are one module, so they are set out together and line up".format(
            ", ".join(one_line(t.name) for t in things[:6]), ", ".join(one_line(t.name) for t in others[:6])) + other if others else ""
        return [*known, *(thing for thing in things if thing not in known)], args, said
    return things, args, ""


def _cleared(filled, things):
    """
    Take away the copies that the same things were set out in before in the same way. Whoever does it again has changed their
    mind: two sets of windows in one wall are never meant. Returns what to say.
    """
    on, side, *names = filled.split("\n")
    scene, gone = bpy.context.scene, 0

    def same(value):
        other = str(value or "").split("\n")
        return len(other) > 2 and other[0] == on and set(other[2:]) <= set(names) and (other[1] == side or 'TOP' not in (side, other[1]) and 'ALL' in (side, other[1]))
    for obj in [obj for obj in scene.objects if copies.TAG in obj and same(obj.get(_FILLED))]:
        gone += obj[copies.TAG]
        desk.now().along.add(obj.name)  # The new one gets its name.
        bpy.data.objects.remove(obj)
    for folder in [c for c in scene.collection.children_recursive if same(c.get(_FILLED))]:
        for thing in things:
            if thing.name in folder.objects:
                if thing.name not in scene.collection.objects:
                    scene.collection.objects.link(thing)
                folder.objects.unlink(thing)
        for obj in list(folder.objects):
            gone += 1
            bpy.data.objects.remove(obj)
        bpy.data.collections.remove(folder)
    return ". The {:d} copies that {:s} before are removed".format(gone, "filled this side" if side in SIDES else "were set out like this") if gone else ""


def repeat(args):
    """The tool ``repeat``."""
    things = [find(name) for name in dict.fromkeys(args["names"])]
    if not things:
        raise ToolError("names needs at least one object")
    how = args["how"]
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    if how == 'GRID' and args.get("on") and args.get("side"):
        how = 'FACE'
    together_with = ""
    if how == 'FACE':
        things, args, together_with = _module(things, args)
    first = things[0]
    start = numpy.array(first.matrix_world.translation, numpy.float64)
    boxes = [motion._bounds(thing) for thing in things]
    low = Vector([min(box[0][i] for box in boxes) for i in range(3)])
    high = Vector([max(box[1][i] for box in boxes) for i in range(3)])
    own = high - low
    count = args.get("count", 0)
    if how in {'LINE', 'CIRCLE', 'SCATTER'} and count < 2 or how == 'CURVE' and count < 1 and not args.get("step"):
        raise ToolError("{:s} needs count: how many there are in all, with the one that is there".format(how))
    chance = numpy.random.default_rng(args.get("seed", 1))
    turns, extra, note = None, "", together_with
    moves = how in {'FACE', 'CURVE', 'SCATTER'}  # Its places are not where the first one stands now, so that goes there.

    if how == 'FACE':
        places, turns, extra = _filled(args, low, high, start)
    elif how == 'LINE':
        if ("to" in args) == ("step" in args):
            raise ToolError("LINE needs either step, from each one to the next, or to, where the last one belongs")
        step = (numpy.array(vector(args["to"], "to")) - start) / (count - 1) if "to" in args else numpy.array(vector(args["step"], "step"))
        places = start + numpy.arange(min(count, _MOST + 1))[:, None] * step
        gap = max(abs(s) - o for s, o in zip(step, own)) if any(step) else -min(own)
        extra = "each {!s} further than the one before, with {:s} m between them".format(rounded(step), figure(max(gap, 0.0)))
    elif how == 'GRID':
        counts = list(args.get("counts") or ())
        if "step" in args and 0 < len(counts) < 3:
            # Two numbers for two directions: those in which there is a step.
            ways = [i for i in range(3) if args["step"][i]]
            ways += [i for i in range(3) if i not in ways and len(ways) < len(counts)]
            if len(ways) == len(counts) or all(n == 1 for n in counts[len(ways):]):
                given, counts = counts, [1, 1, 1]
                for i, n in zip(ways, given):
                    counts[i] = n
        if len(counts) != 3 or "step" not in args or min(counts, default=0) < 1:
            raise ToolError("GRID needs three counts, for x, y and z, such as [10, 1, 20], and step, the metres from each to the next in x, y and z. "
                            "To fill the side of something, FACE with on, side and counts [columns, rows] is easier")
        if counts[0] * counts[1] * counts[2] > _MOST:
            raise ToolError("that is {:d} copies; at most {:d} at once. Repeat a finished block of them instead".format(math.prod(counts), _MOST))
        x, y, z = (numpy.arange(n) * s for n, s in zip(counts, args["step"]))
        places = start + numpy.stack(numpy.meshgrid(x, y, z, indexing='ij'), axis=-1).reshape(-1, 3)
        extra = "with {:s} m between them".format(", ".join(
            "{:s} in {:s}".format(figure(abs(s) - o), axis) for n, s, o, axis in zip(counts, args["step"], own, "xyz") if n > 1))
    elif how == 'CIRCLE':
        around = [numpy.array(corner, numpy.float64) for corner in motion._bounds(find(args["on"]))] if args.get("on") else None
        if "centre" in args:
            centre = numpy.array(vector(args["centre"], "centre"))
        else:
            centre = numpy.array([0.0, 0.0, start[2]]) if around is None else (around[0] + around[1]) / 2
        arm = start - centre
        radius = math.hypot(arm[0], arm[1])
        wanted = args.get("radius") or (args.get("apart") if radius < 1e-9 else None) or (
            float(max((around[1] - around[0])[:2]) / 2) if around is not None else None)
        if wanted:
            # Out to where it belongs, on the side where it is, or on the right if it is in the middle. What is not at the
            # height of the thing it goes around comes to the middle of it.
            way = arm[:2] / radius if radius > 1e-9 else numpy.array([1.0, 0.0])
            near = 0.05 * own.z
            stands = around is not None and any(abs(low.z - at[2]) <= touch(max(own), 1e-5) for at in around)
            level = around is None or stands or radius > 1e-9 and low.z <= around[1][2] + near and high.z >= around[0][2] - near
            arm = numpy.array([*(way * wanted), arm[2] if level else 0.0])
            radius, moves = wanted, True
            if around is not None and args.get("radius"):
                free = radius - max(own.x, own.y) / 2 - float(max((around[1] - around[0])[:2]) / 2)
                if free > touch(max(own), 1e-5):
                    note += ". WARNING: there are {0:s} m between them and {1:s}. Without radius each of them is set half into the edge of {1:s}; repeat " \
                        "again like that if they belong on it".format(figure(free), one_line(args["on"]))
        if not radius > 0:
            raise ToolError("{:s} stands in the centre of the circle. Give radius, or on, the object they go around".format(one_line(first.name)))
        angle = args.get("angle", 360.0)
        full = abs(abs(angle) % 360) < 1e-6 and not args.get("rise")
        steps = numpy.radians(angle) * numpy.arange(min(count, _MOST + 1)) / (count if full else count - 1)
        cos, sin = numpy.cos(steps), numpy.sin(steps)
        places = centre + numpy.stack([arm[0] * cos - arm[1] * sin, arm[0] * sin + arm[1] * cos,
                                       arm[2] + args.get("rise", 0.0) * numpy.arange(len(steps)) / (count - 1)], axis=1)
        turns = numpy.stack([steps * 0, steps * 0, steps], axis=1) if args.get("turn", True) else None
        extra = "in a circle of radius {:s} m, one every {:s} degrees".format(figure(radius), figure(math.degrees(steps[1] - steps[0])))
    elif how == 'CURVE':
        line = [vector(p, "point") for p in args["points"]] if args.get("points") else _curve_points(args["path"]) if args.get("path") else None
        if line is None:
            raise ToolError("CURVE needs path, the name of a curve, or points")
        whole = sum((b - a).length for a, b in zip(line, line[1:]))
        if count < 1:
            count = max(int(round(whole / max(Vector(args["step"]).length, 1e-9))) + 1, 1)
        if count > _MOST:
            raise ToolError("that is {:d} copies; at most {:d} at once".format(count, _MOST))
        places, along, length = _line(line, count, "CURVE")
        if args.get("turn", True):
            # The way the thing itself points, its x, goes along the line.
            level = numpy.hypot(along[:, 0], along[:, 1])
            turns = numpy.stack([level * 0, -numpy.arctan2(along[:, 2], level), numpy.arctan2(along[:, 1], along[:, 0])], axis=1)
        extra = "along {:s} m, one every {:s} m, their x along the line".format(figure(length), figure(length / max(count - 1, 1)))
    elif how == 'SCATTER':
        places, facing = _scattered(args, min(count, _MOST), chance, max(own.x, own.y))
        if len(places) < count:
            note = ". Only {:d} of {:d} found room; give a smaller apart for more".format(len(places), count)
        if args.get("upright", True):
            places = places + numpy.array([0.0, 0.0, start[2] - low.z])  # They stand on the ground with their feet.
        else:
            lean = [Vector((0, 0, 1)).rotation_difference(Vector(f)).to_euler() for f in facing]
            turns = numpy.array(lean, numpy.float64)
            places = places + facing * (start[2] - low.z)
        extra = "over {:s}".format(one_line(args["on"]))
    else:
        if not args.get("points"):
            raise ToolError("PLACES needs points: where each copy belongs")
        places = numpy.array([start, *(vector(p, "point") for p in args["points"])])
        extra = "at the {:d} places given".format(len(args["points"]))
    count = len(places)
    if count > _MOST:
        raise ToolError("that is {:d} copies; at most {:d} at once. Repeat a finished block of them instead".format(count, _MOST))
    turns = numpy.zeros((count, 3)) if turns is None else turns
    sizes = numpy.ones(count)
    if args.get("vary_turn"):
        turns = turns + numpy.stack([numpy.zeros(count), numpy.zeros(count), numpy.radians(chance.uniform(-1, 1, count) * args["vary_turn"])], axis=1)
    if args.get("vary_size"):
        sizes = 1 + chance.uniform(-1, 1, count) * min(max(args["vary_size"], 0.0), 0.9)
    if not moves:
        turns[0], sizes[0] = 0.0, 1.0

    base = first.name
    together = args["as_one"] if "as_one" in args else count * len(things) > _SEPARATE
    if together and any(thing.type not in {'MESH', 'CURVE', 'FONT', 'SURFACE', 'CURVES'} for thing in things):
        raise ToolError("only shapes can be shown as one; give as_one false and fewer copies for lamps and other things")
    called = args.get("name")
    if not called or called in bpy.context.scene.objects:
        called = first.name + " copies"
    where = {
        'FACE': lambda: args.get("side", 'FRONT'), 'CIRCLE': lambda: "CIRCLE {!s}".format([round(float(v), 5) + 0.0 for v in centre[:2]]),
        'LINE': lambda: "LINE {!s}".format([round(float(v), 3) + 0.0 for v in step / max(numpy.linalg.norm(step), 1e-12)]),
        'GRID': lambda: "GRID " + "".join(axis for axis, n in zip("xyz", counts) if n > 1), 'CURVE': lambda: "CURVE " + args.get("path", "through points"),
        'SCATTER': lambda: "SCATTER {!s}".format(args.get("seed", 1)), 'PLACES': lambda: "PLACES"}[how]()
    # Another arrangement of the same things in the same way is a second try. PLACES says nothing of the kind.
    filled = "\n".join([args["on"] if how in {'FACE', 'SCATTER'} else "", where, *sorted(thing.name for thing in things)])
    if how != 'PLACES':
        note += _cleared(filled, things)
    if together:
        whole = copies.make(called, things, places[1:], turns[1:], sizes[1:])
        whole[_FILLED] = filled
        holder = whole
        bpy.context.view_layer.update()
        reach = copies.reach(whole)
        made = "{:s} shows {:d} copies of {:s} as one light object. Change {:s} and all copies change; object.duplicates_make_real makes them " \
            "separate objects".format(one_line(whole.name), count - 1, ", ".join(one_line(t.name) for t in things[:6]), one_line(first.name))
    else:
        scene = bpy.context.scene
        folder = bpy.data.collections.new(called if args.get("name") == called else base + " copies")
        holder = folder
        folder[_FILLED], folder[FIRST] = filled, "\n".join(thing.name for thing in things)
        scene.collection.children.link(folder)
        for thing in things:  # All of them together, the first too, so that all can be meant by one name.
            folder.objects.link(thing)
            if thing.name in scene.collection.objects:
                scene.collection.objects.unlink(thing)
        origin = Matrix.Translation(-Vector(start))
        lows, highs, names = [], [], []
        for place, turn, size in zip(places[1:].tolist(), turns[1:].tolist(), sizes[1:].tolist()):
            move = Matrix.LocRotScale(Vector(place), Euler(turn), Vector((size,) * 3)) @ origin
            for thing in things:
                other = thing.copy()  # It shares the shape and the material, so a change of those changes all.
                other.parent, other.matrix_world = None, move @ thing.matrix_world
                folder.objects.link(other)
                other.select_set(False)  # What is chosen stays chosen, and not thousands with it.
                names.append(other.name)
        bpy.context.view_layer.update()
        for name in names:
            box = motion._bounds(scene.objects[name])
            lows.append(box[0])
            highs.append(box[1])
        reach = Vector([min(l[i] for l in lows) for i in range(3)]), Vector([max(h[i] for h in highs) for i in range(3)])
        made = "made {:d} copies: {:s}{:s}, in the collection {:s}. They share one shape and material: changing the mesh or the material of one " \
            "changes all".format(len(names), ", ".join(one_line(n) for n in names[:3]), " to " + one_line(names[-1]) if len(names) > 3 else "",
                                 one_line(folder.name))
    if moves:
        # Afterwards, because the copies were made from how it stood.
        move = Matrix.LocRotScale(Vector(places[0]), Euler(turns[0]), Vector((sizes[0],) * 3)) @ Matrix.Translation(-Vector(start))
        for thing in things:
            thing.matrix_world = move @ thing.matrix_world
        bpy.context.view_layer.update()
        if how == 'FACE':
            now = [motion._bounds(thing) for thing in things]
            holder[_MODULE] = json.dumps({
                "before": [list(low), list(high)], "now": [[f(box[k][i] for box in now) for i in range(3)] for k, f in ((0, min), (1, max))],
                "move": [list(row) for row in move], "counts": list(args.get("counts") or ()),
                "args": {key: args[key] for key in ("margin", "into", "above") if key in args}})
        plan.settle([thing.name for thing in things])
        note += ". {:s} went to the first place".format(", ".join(one_line(t.name) for t in things[:6]))
    if how == 'FACE' and 1 < len(things) <= 20:
        note += _beside(things)
    if how == 'FACE' and where != 'TOP':
        flat = [(thing.name, upright) for thing in things for upright in [plan.lying(thing.name, thing.dimensions)] if upright]
        if flat:
            note += ". WARNING: {:s} lies flat and sticks out of the wall like a shelf. To stand in the wall its size has to be {!s}: set that with " \
                "update_object, then repeat again".format(one_line(flat[0][0]), rounded(flat[0][1]))
    text = "{:s}, {:s}. The copies reach from {!s} to {!s}{:s}".format(made, extra, rounded(reach[0]), rounded(reach[1]), note)
    if 1 < count <= 50_000:
        tree = KDTree(count)
        for index, place in enumerate(places.tolist()):
            tree.insert(place, index)
        tree.balance()
        nearest = min(tree.find_n(place, 2)[1][2] for place in places[::max(count // 2000, 1)].tolist())
        if nearest < min(own) * 0.98 and nearest < max(own) * 0.5:
            text += ". WARNING: some are only {:s} m from the next, middle to middle, and one is {!s} m big, so they run into each other".format(
                figure(nearest), rounded(own))
    return text
