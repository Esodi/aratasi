# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Labels, stickers, signs and logos that lie on a surface as paper does.

From the point where the middle of the label is to be, the surface is laid flat triangle by triangle, as one unrolls a tin. So a
label keeps its size and its proportions on whatever is bent one way, and is stretched as little as can be where a thing is bent both
ways. How large it came out and how much of it lies on the surface is measured afterwards.
"""

import heapq
import json
import math
import os

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .. import materials, project, stages, weave
from . import files, painting
from .base import ToolError, find_mesh, one_line, rounded

_MARK = "aratasi_label"  # On nodes and pictures: which label they belong to.
_KNOWN = "aratasi_labels"  # On a mesh: its labels, as JSON.
_NOWHERE = -9.0
_SIDES = {'FRONT': (0, -1, 0), 'BACK': (0, 1, 0), 'LEFT': (-1, 0, 0), 'RIGHT': (1, 0, 0), 'TOP': (0, 0, 1), 'BOTTOM': (0, 0, -1)}


# -----------------------------------------------------------------------------
# Laid flat

def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _away(a, b):
    """How far the middle of the label is from a line between two flat points."""
    along = b[0] - a[0], b[1] - a[1]
    length = along[0] ** 2 + along[1] ** 2
    share = min(max(-(a[0] * along[0] + a[1] * along[1]) / length, 0.0), 1.0) if length > 0 else 0.0
    return math.hypot(a[0] + share * along[0], a[1] + share * along[1])


def unroll(points, triangles, faces, start, middle, up, reach):
    """
    Lay the surface flat around ``middle``, a point in the triangle ``start``, as far as ``reach``. ``up`` is where the top of the label is.
    Returns ``(a flat place for each point, whether each triangle lies well)``. Triangles of one face are kept together.
    """
    corner = points[triangles[start]]
    normal = np.cross(corner[1] - corner[0], corner[2] - corner[0])
    normal /= max(np.linalg.norm(normal), 1e-20)
    tall = up - normal * (up @ normal)
    if np.linalg.norm(tall) < 1e-3:
        tall = np.array((0, 1.0, 0)) - normal * normal[1]
    tall /= np.linalg.norm(tall)
    wide = np.cross(tall, normal)
    # Only what can be within reach is looked at.
    middles = points[triangles].mean(axis=1)
    size = np.linalg.norm(points[triangles] - middles[:, None], axis=2).max(axis=1)
    near = np.flatnonzero(np.linalg.norm(middles - middle, axis=1) - size <= reach * 1.05)
    if len(near) > 400_000:
        raise ToolError("the surface there has {:d} triangles under the label; lower the detail of the thing first".format(len(near)))
    beside, around = {}, {}
    for t in near.tolist():
        a, b, c = triangles[t].tolist()
        for one, other in ((a, b), (b, c), (c, a)):
            beside.setdefault((min(one, other), max(one, other)), []).append(t)
        for v in (a, b, c):
            around.setdefault(v, []).append(t)
    flat = {int(v): (float((points[v] - middle) @ wide), float((points[v] - middle) @ tall)) for v in triangles[start]}
    done, well, heap = {start}, {start}, []

    def push(t):
        a, b, c = triangles[t].tolist()
        for one, other, third in ((a, b, c), (b, c, a), (c, a, b)):
            for t2 in beside.get((min(one, other), max(one, other)), ()):
                if t2 not in done:
                    far = _away(flat[one], flat[other])
                    if far <= reach or faces[t2] == faces[t]:
                        heapq.heappush(heap, (-1.0 if faces[t2] == faces[t] else far, one, other, third, t2))

    def guess(one, other, third, v):
        """Where ``v`` comes to lie, on the other side of the edge than ``third``."""
        a, b, p = points[one], points[other], points[v]
        along, length = b - a, float(np.linalg.norm(b - a))
        if length < 1e-12:
            return None
        along = along / length
        x = float((p - a) @ along)
        high = float(np.linalg.norm(p - a - x * along))
        fa, fb = flat[one], flat[other]
        e = fb[0] - fa[0], fb[1] - fa[1]
        n = math.hypot(*e)
        if n < 1e-12:
            return None
        e = e[0] / n, e[1] / n
        side = -1.0 if _cross(e, (flat[third][0] - fa[0], flat[third][1] - fa[1])) > 0 else 1.0
        return fa[0] + e[0] * x - e[1] * high * side, fa[1] + e[1] * x + e[0] * high * side
    push(start)
    while heap:
        _far, one, other, third, t = heapq.heappop(heap)
        if t in done:
            continue
        done.add(t)
        v = next((int(v) for v in triangles[t] if v not in (one, other)), None)
        if v is None:
            continue
        if v not in flat:
            found = [guess(one, other, third, v)]
            for t2 in around.get(v, ()):  # Others that can say where it lies are asked too, so that errors do not add up.
                known = [int(q) for q in triangles[t2] if q != v]
                if t2 != t and len(known) == 2 and known[0] in flat and known[1] in flat:
                    back = next((int(q) for t3 in beside.get((min(known), max(known)), ()) if t3 in well for q in triangles[t3] if q not in known), None)
                    if back is not None and back in flat:
                        found.append(guess(known[0], known[1], back, v))
            found = [f for f in found if f is not None]
            if not found:
                continue
            first = found[0]
            length = float(np.linalg.norm(points[v] - points[one])) + 1e-12
            found = [f for f in found if math.hypot(f[0] - first[0], f[1] - first[1]) < 0.3 * length]
            flat[v] = sum(f[0] for f in found) / len(found), sum(f[1] for f in found) / len(found)
        # At the corner of a box three sides meet, and paper cannot lie on all three.
        a, b, c = triangles[t].tolist()
        fits = True
        for p, q in ((a, b), (b, c), (c, a)):
            real, laid = float(np.linalg.norm(points[p] - points[q])), math.hypot(flat[p][0] - flat[q][0], flat[p][1] - flat[q][1])
            fits = fits and abs(laid - real) <= 0.35 * real + 1e-9
        if fits:
            well.add(t)
            push(t)
    table, lies = np.full((len(points), 2), np.nan), np.zeros(len(triangles), bool)
    for v, place in flat.items():
        table[v] = place
    lies[list(well)] = True
    return table, lies


def project_on(points, triangles, _faces, start, middle, up, reach):
    """The same for a surface that no paper can lie on: the label is thrown on from in front, like a print."""
    corners = points[triangles]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    areas = np.linalg.norm(normals, axis=1)
    away = np.linalg.norm(corners.mean(axis=1) - middle, axis=1)
    own = normals[start] / max(areas[start], 1e-20)
    ahead = normals[(away < reach) & (normals @ own > 0)].sum(axis=0) + normals[start]  # As the surface looks there on the whole.
    ahead = ahead / max(np.linalg.norm(ahead), 1e-20)
    tall = up - ahead * (up @ ahead)
    tall /= max(np.linalg.norm(tall), 1e-9)
    size = np.linalg.norm(corners - corners.mean(axis=1)[:, None], axis=2).max(axis=1)
    lies = (normals @ ahead > 0.17 * areas) & (away - size <= reach * 1.3)
    tree, step = BVHTree.FromPolygons(points.tolist(), triangles.tolist()), float(np.ptp(points, axis=0).max())
    for t in np.flatnonzero(lies):  # Only what is seen from in front, and nothing behind it.
        centre = corners[t].mean(axis=0)
        hit = tree.ray_cast(Vector(centre + ahead * step * 2), Vector(-ahead))
        lies[t] = hit[0] is not None and (hit[2] == t or (np.array(hit[0]) - centre) @ ahead < 1e-4 * step)
    return np.stack([(points - middle) @ np.cross(tall, ahead), (points - middle) @ tall], axis=1), lies


# -----------------------------------------------------------------------------
# Pictures of words

def _letters(text, bold):
    """Writing as flat triangles, one high for each line."""
    curve = bpy.data.curves.new("Label", 'FONT')
    curve.body, curve.align_x, curve.size = text, 'CENTER', 1.0
    curve.offset = 0.012 if bold else 0.0
    obj = bpy.data.objects.new("Label", curve)
    bpy.context.scene.collection.objects.link(obj)
    try:
        bpy.context.view_layer.update()
        shown = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = shown.to_mesh()
        mesh.calc_loop_triangles()
        points, corners = np.empty(len(mesh.vertices) * 3, np.float32), np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.vertices.foreach_get("co", points)
        mesh.loop_triangles.foreach_get("vertices", corners)
        shown.to_mesh_clear()
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.curves.remove(curve)
    if not len(corners):
        raise ToolError("there is nothing to be seen of this text")
    return points.reshape(-1, 3)[corners][:, :2].reshape(-1, 3, 2).astype(np.float64)


def _to_screen(linear):
    linear = np.asarray(linear, np.float32)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.maximum(linear, 1e-9) ** (1 / 2.4) - 0.055)


def written(name, text, color, background, ratio, bold=True):
    """``(picture, height for a width of one)`` with words on it. ``ratio`` is that height if it is given."""
    where = _letters(text, bold)
    low, high = where.reshape(-1, 2).min(axis=0), where.reshape(-1, 2).max(axis=0)
    lines = text.count("\n") + 1
    room = np.array((high[0] - low[0], max(high[1] - low[1], 0.72)))
    edge = 0.32 if background else 0.06
    whole = room + 2 * edge
    if ratio:  # The words keep their form and get more room at two sides.
        whole = np.array((max(whole[0], whole[1] / ratio), max(whole[1], whole[0] * ratio)))
    ratio = whole[1] / whole[0]
    scale = max(1600 / max(whole), min(110.0 / 1.0, 4096 / max(whole)) if lines > 6 else 0)
    columns, rows = max(int(whole[0] * scale), 8), max(int(whole[1] * scale), 8)
    fine = 3
    middle = (low + high) / 2
    side = max(columns, rows) * fine
    placed = (where - middle + whole / 2) * scale * fine / side
    ink = np.zeros(side * side, bool)
    for _which, x, y, weights in painting._pixels_of(placed, side):
        real = weights.min(axis=1) >= 0
        ink[y[real] * side + x[real]] = True
    ink = ink.reshape(side, side)[:rows * fine, :columns * fine].reshape(rows, fine, columns, fine).mean(axis=(1, 3)).astype(np.float32)
    pixels = np.zeros((rows, columns, 4), np.float32)
    letters = _to_screen(materials.hex_color(color)[:3])
    if background:
        paper, corner = _to_screen(materials.hex_color(background)[:3]), 0.09 * min(rows, columns)
        y, x = np.mgrid[:rows, :columns] + 0.5
        dx, dy = np.maximum(np.maximum(corner - x, x - (columns - corner)), 0), np.maximum(np.maximum(corner - y, y - (rows - corner)), 0)
        pixels[..., :3] = paper * (1 - ink[..., None]) + letters * ink[..., None]
        pixels[..., 3] = np.clip(corner - np.hypot(dx, dy) + 0.5, 0, 1)
    else:
        pixels[..., :3], pixels[..., 3] = letters, ink
    image = bpy.data.images.new(name, columns, rows, alpha=True)
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()
    return image, ratio


# -----------------------------------------------------------------------------
# Onto the surface

def _shape(obj):
    """``(points in the scene, triangles, the face and the corners of each)``, as it is seen, for the points it is made of."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    if not count:
        raise ToolError("{:s} has no surface".format(one_line(obj.name)))
    triangles, loops, faces = np.empty(count * 3, np.int32), np.empty(count * 3, np.int32), np.empty(count, np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    mesh.loop_triangles.foreach_get("loops", loops)
    mesh.loop_triangles.foreach_get("polygon_index", faces)
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    shown = [m for m in obj.modifiers if m.show_viewport]
    if shown and all(m.type in {'SUBSURF', 'SMOOTH', 'CORRECTIVE_SMOOTH', 'CAST', 'SIMPLE_DEFORM', 'WAVE'} for m in shown):
        seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        if len(seen.vertices) >= len(mesh.vertices):  # The points it is made of come first.
            table = np.empty(len(seen.vertices) * 3, np.float32)
            seen.vertices.foreach_get("co", table)
            points = table[:len(points)]
    matrix = np.array(obj.matrix_world, np.float64)
    points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    triangles, loops = triangles.reshape(-1, 3), loops.reshape(-1, 3)
    if np.linalg.det(matrix[:3, :3]) < 0:
        triangles, loops = triangles[:, ::-1], loops[:, ::-1]
    # Points in the same place count as one, or a thing in pieces would come apart.
    grain = max(float(np.ptp(points, axis=0).max()) * 1e-6, 1e-9)
    _unique, same = np.unique(np.round(points / grain).astype(np.int64), axis=0, return_inverse=True)
    same = same.reshape(-1)
    joined = np.empty((same.max() + 1, 3))
    joined[same] = points
    return joined, same[triangles], faces, loops


def _spot(obj, points, triangles, args):
    """``(place, triangle)`` for the middle of the label, and which way its top is."""
    tree = BVHTree.FromPolygons(points.tolist(), triangles.tolist())
    size = float(np.ptp(points, axis=0).max())
    if "at" in args:
        at = Vector(args["at"])
        spot, _normal, face, away = tree.find_nearest(at)
        if spot is None or away > max(0.15 * size, 1e-4):
            raise ToolError("the point {!s} is {:.3g} m away from the surface of {:s}, which reaches from {!s} to {!s}".format(
                rounded(at), away or 0.0, one_line(obj.name), rounded(points.min(axis=0)), rounded(points.max(axis=0))))
    else:
        out = Vector(_SIDES[args.get("side", 'FRONT')])
        middle = Vector((points.min(axis=0) + points.max(axis=0)) / 2)
        spot, _normal, face, _away_ = tree.ray_cast(middle + out * size * 2, -out)
        if spot is None:
            spot, _normal, face, _away_ = tree.find_nearest(middle + out * size)
    corner = points[triangles[face]]
    normal = np.cross(corner[1] - corner[0], corner[2] - corner[0])
    normal = normal / max(np.linalg.norm(normal), 1e-20)
    up = np.array((0.0, 1.0, 0.0)) if abs(normal[2]) > 0.94 else np.array((0.0, 0.0, 1.0))
    return np.array(spot, np.float64), int(face), up, normal


def _facts(points, triangles, places, well, width, height):
    """
    How a label lies, looked at in 40 x 40 places: how much of it is on the surface, how much it is stretched, the sharpest bend under it,
    and how much of it is torn, so that what is side by side on the label is not so on the surface.
    """
    side = 40
    y, x = (np.mgrid[:side, :side] + 0.5) / side
    spots = np.stack([x.ravel(), y.ravel()], axis=1)
    found, at = np.full(len(spots), -1), np.full((len(spots), 3), np.nan)
    where = places[well]
    near = (where[..., 0].min(axis=1) < 1) & (where[..., 0].max(axis=1) > 0) & (where[..., 1].min(axis=1) < 1) & (where[..., 1].max(axis=1) > 0)
    well, where = well[near], where[near]
    corners = points[triangles[well]]
    for begin in range(0, len(well), 4000):
        a, b, c = (where[begin:begin + 4000, i] for i in range(3))
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
        good = np.abs(area) > 1e-14
        area = np.where(good, area, 1.0)
        first = ((b[:, 0] - spots[:, None, 0]) * (c[:, 1] - spots[:, None, 1]) - (c[:, 0] - spots[:, None, 0]) * (b[:, 1] - spots[:, None, 1])) / area
        second = ((c[:, 0] - spots[:, None, 0]) * (a[:, 1] - spots[:, None, 1]) - (a[:, 0] - spots[:, None, 0]) * (c[:, 1] - spots[:, None, 1])) / area
        inside = (first >= -1e-6) & (second >= -1e-6) & (first + second <= 1 + 1e-6) & good
        hit = np.flatnonzero(inside.any(axis=1))
        which = inside[hit].argmax(axis=1)
        found[hit] = begin + which
        weights = np.stack([first[hit, which], second[hit, which], 1 - first[hit, which] - second[hit, which]], axis=1)
        at[hit] = np.einsum('ij,ijk->ik', weights, corners[begin + which])
    on = found >= 0
    if not on.any():
        return 0.0, 1.0, 0.0, 0.0
    # What one metre on the label is on the surface, in the direction where it differs most.
    flat = where * (width, height)
    e1, e2 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    f = np.stack([flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]], axis=2)
    ok = np.abs(np.linalg.det(f)) > 1e-18
    f[~ok] = np.eye(2)
    worst = np.linalg.svd(np.einsum('nij,njk->nik', np.stack([e1, e2], axis=2), np.linalg.inv(f)), compute_uv=False)
    off = np.where(ok, np.maximum(worst[:, 0], 1 / np.maximum(worst[:, 1], 1e-6)), 1.0)
    normal = np.cross(e1, e2)
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-20)[:, None]
    looks = np.full((side * side, 3), np.nan)
    looks[on] = normal[found[on]]
    looks, at = looks.reshape(side, side, 3), at.reshape(side, side, 3)
    bend, torn, pairs = 1.0, 0, 0
    for one, other, step in ((np.s_[1:], np.s_[:-1], height / side), (np.s_[:, 1:], np.s_[:, :-1], width / side)):
        both = (looks[one] * looks[other]).sum(axis=2)
        both = both[~np.isnan(both)]
        apart = np.linalg.norm(at[one] - at[other], axis=2)
        apart = apart[~np.isnan(apart)]
        bend, torn, pairs = min(bend, float(both.min(initial=1.0))), torn + int((apart > 3 * step).sum()), pairs + len(apart)
    return float(on.mean()), float(np.percentile(off[found[on]], 95)), math.degrees(math.acos(max(min(bend, 1.0), -1.0))), torn / max(pairs, 1)


def _framed(places):
    """Whether the surface goes on past the label on all four sides, so that what is missing of it is in gaps."""
    low, high = places.reshape(-1, 2).min(axis=0), places.reshape(-1, 2).max(axis=0)
    return bool((low < 0.02).all() and (high > 0.98).all())


def _on_material(material, name, image, rough, strength):
    tree, w = material.node_tree, weave.Weave(material.node_tree)
    before = set(tree.nodes)
    where = w.node('ShaderNodeAttribute', attribute_name=name).outputs["Vector"]
    picture = w.node('ShaderNodeTexImage', (("Vector", where),), extension='CLIP')
    picture.image, picture["aratasi_rough"], picture["aratasi_strength"] = image, rough, strength
    here = w.math('GREATER_THAN', w.node('ShaderNodeSeparateXYZ', ((0, where),)).outputs[2], 0.5)
    share = w.math('MULTIPLY', w.math('MULTIPLY', picture.outputs["Alpha"], here), strength)
    for key, kind, value in (("Base Color", 'RGBA', picture.outputs["Color"]), ("Roughness", 'FLOAT', rough), ("Metallic", 'FLOAT', 0.0)):
        socket = painting.beneath(material)[key]
        mix = w.node('ShaderNodeMix', data_type=kind)
        mix["aratasi_mixes"] = True
        a, b, factor = (next(s for s in mix.inputs if s.enabled and s.name == n) for n in ("A", "B", "Factor"))
        a.default_value = socket.default_value
        if socket.is_linked:
            tree.links.new(socket.links[0].from_socket, a)
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, b)
        else:
            b.default_value = value
        tree.links.new(share, factor)
        tree.links.new(next(s for s in mix.outputs if s.enabled), socket)
    shader = painting.surface_of(material)
    for i, node in enumerate(set(tree.nodes) - before):
        node[_MARK], node.label, node.hide = name, name, True
        node.location = shader.location.x - 500, shader.location.y + 260 + 34 * i


def _off_material(material, name):
    tree = material.node_tree
    nodes = [n for n in tree.nodes if n.get(_MARK) == name] if tree is not None else []
    for mix in [n for n in nodes if "aratasi_mixes" in n]:
        a, out = next(s for s in mix.inputs if s.enabled and s.name == "A"), next(s for s in mix.outputs if s.enabled)
        for target in [link.to_socket for link in out.links]:
            if a.is_linked:
                tree.links.new(a.links[0].from_socket, target)
            else:
                for link in list(target.links):
                    tree.links.remove(link)
                target.default_value = a.default_value
    for node in nodes:
        tree.nodes.remove(node)
    return bool(nodes)


def known(mesh):
    try:
        return json.loads(mesh.get(_KNOWN, "{}"))
    except ValueError:
        return {}


def told(obj):
    """What lies on a thing, in words: labels, and what time left."""
    from . import aging
    if obj is None or obj.type != 'MESH':
        return ""
    over = {}
    for slot in obj.material_slots:
        for kind, how in aging.layers_of(slot.material).items():
            over[kind] = how.get("covers") if isinstance(how, dict) else None
    words = ["{:s}{:s}".format(kind.lower(), " on {:.0f} % of it".format(much) if isinstance(much, (int, float)) else "") for kind, much in over.items()]
    words += ["label {:s}, {:.3g} m wide, {:s}".format(name.removeprefix("Label "), how.get("width", 0), how.get("looks", "a picture")) for name, how in known(obj.data).items()]
    return ", ".join(words)


def keep(obj):
    """The labels on a thing: what it takes to put them on another material."""
    found = {}
    for slot in obj.material_slots:
        for node in slot.material.node_tree.nodes if slot.material is not None and slot.material.node_tree is not None else ():
            if node.get(_MARK) and node.bl_idname == 'ShaderNodeTexImage' and node.image is not None and node[_MARK] in obj.data.attributes:
                found[node[_MARK]] = node.image, node.get("aratasi_rough", 0.45), node.get("aratasi_strength", 1.0)
    return found


def again(material, found):
    for name, (image, rough, strength) in found.items():
        _on_material(material, name, image, rough, strength)


def _take_off(obj, name):
    gone = False
    for material in {slot.material for slot in obj.material_slots if slot.material is not None}:
        gone = _off_material(material, name) or gone
    if name in obj.data.attributes:
        obj.data.attributes.remove(obj.data.attributes[name])
    names = known(obj.data)
    if names.pop(name, None) is not None:
        obj.data[_KNOWN] = json.dumps(names)
        gone = True
    return gone


def add_label(args):
    """The tool ``add_label``."""
    obj = find_mesh(args["name"])
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    path = ""
    if args.get("file"):
        path = files._attached(args["file"]) or files._entry(args["file"]).path
        if project.kind_of(path) != 'PICTURE':
            raise ToolError("{:s} is no picture".format(one_line(os.path.basename(path))))
    label = one_line(args.get("label") or str(args.get("text") or "").replace("\\n", "\n").strip().split("\n")[0] or os.path.splitext(os.path.basename(path))[0] or "Label")[:40]
    attribute = "Label " + label
    if args.get("remove"):
        if not _take_off(obj, attribute):
            raise ToolError("there is no label {!r} on {:s}; there are: {:s}".format(label, one_line(obj.name), ", ".join(n[6:] for n in known(obj.data)) or "none"))
        return "took the label {:s} off {:s}".format(label, one_line(obj.name))
    if not args.get("file") and not args.get("text") and args.get("label"):
        args = {**args, "text": args["label"]}  # What it is called is what is written on it.
    if bool(args.get("file")) == bool(args.get("text")):
        raise ToolError("give either file, a picture, or text, what is written on it")
    if not args.get("width", 0) > 0:
        raise ToolError("give width, how wide the label is on the surface, in metres")
    width, height = float(args["width"]), args.get("height")
    if height is not None and not height > 0:
        raise ToolError("height is in metres")
    points, triangles, faces, loops = _shape(obj)
    middle, start, up, normal = _spot(obj, points, triangles, args)
    note = ""
    if args.get("text"):
        image, ratio = written(label, str(args["text"]).replace("\\n", "\n"), args.get("color") or "#1C1C1E", args.get("background"), height / width if height else 0, args.get("bold", True))
    else:
        from . import dressing
        image = dressing._load(path, True)
        ratio = image.size[1] / image.size[0]
        if height and abs(height / width - ratio) > 0.02 * ratio:  # It is never squeezed.
            width, wanted = min(width, height / ratio), width
            note = ". The picture is {:d} x {:d}, so it is {:.3g} x {:.3g} m within the {:.3g} x {:.3g} m, and not squeezed".format(*image.size, width, width * ratio, wanted, height)
    height = width * ratio
    turn = math.radians(float(args.get("turn", 0)))
    reach, best, printed = math.hypot(width, height) / 2, None, False
    for way in (unroll, project_on):
        flat, well = way(points, triangles, faces, start, middle, up, reach)
        places = (flat @ np.array(((math.cos(turn), -math.sin(turn)), (math.sin(turn), math.cos(turn)))) / (width, height) + 0.5)[triangles]
        # A whole face has the label or has not.
        well &= ~np.isin(faces, np.unique(faces[~well]))
        share, stretched, bend, torn = _facts(points, triangles, places, np.flatnonzero(well), width, height)
        # From in front a print looks right even where it is drawn out on the surface.
        fault = 1 - share + (stretched - 1) * (0.2 if way is project_on else 1.0) + 10 * torn
        if best is None or fault < best[-1] - 0.05:
            best, printed = (places, np.flatnonzero(well), share, stretched, bend, torn, fault), way is project_on
        if share > 0.97 and stretched < 1.15 and not torn:
            break  # It lies as paper does.
    places, well, share, stretched, bend, torn, _fault = best
    if share <= 0:
        raise ToolError("the label does not come to lie on {:s} there".format(one_line(obj.name)))
    _take_off(obj, attribute)
    corners = np.full((len(obj.data.loops), 3), _NOWHERE, np.float32)
    corners[:, 2] = 0
    corners[loops[well].ravel(), :2] = places[well].reshape(-1, 2)
    corners[loops[well].ravel(), 2] = 1
    layer = obj.data.attributes.new(attribute, 'FLOAT_VECTOR', 'CORNER')
    attribute = layer.name
    layer.data.foreach_set("vector", corners.ravel())
    found, left = painting.own_materials(obj)
    if not found:
        obj.data.attributes.remove(layer)
        raise ToolError("{:s} has no ordinary surface that a label could lie on".format(one_line(obj.name)))
    rough, strength = float(np.clip(args.get("roughness", 0.45), 0, 1)), float(np.clip(args.get("strength", 100), 0, 100)) / 100
    for material in found:
        _on_material(material, attribute, image, rough, strength)
    looks = "a picture" if path else "letters {:s} on {:s}".format(str(args.get("color") or "#1C1C1E"), "a label of " + str(args["background"]) if args.get("background") else "the bare surface")
    names, gaps = known(obj.data), printed and share > 0.7 and _framed(places[well])
    names[attribute] = {"width": width, "height": height, "middle": [round(float(v), 5) for v in middle], "share": round(share, 3), "stretched": round(stretched, 3),
                        "lies": 1.0 if gaps else round(share, 3), "looks": looks}
    obj.data[_KNOWN] = json.dumps(names)
    obj.data.update()
    text = "label {:s} on {:s}: {:.4g} x {:.4g} m around {!s}, looking to {!s}. ".format(label, one_line(obj.name), width, height, rounded(middle.tolist()), rounded(normal.tolist()))
    text += "All of it lies on the surface" if share > 0.99 else "{:.0f} % of it lies on the surface, the rest falls into the gaps".format(share * 100) if gaps else "WARNING: only {:.0f} % of it lies on the surface, the rest is cut off; make it smaller or move it".format(share * 100)
    text += ", and keeps its form" if stretched < 1.02 else ", stretched by up to {:.0f} % because the surface is bent both ways".format((stretched - 1) * 100)
    if printed and gaps:
        text += ". The surface is in pieces or folded there, so it is printed on from in front, across the gaps"
    if torn and not printed or bend > 110:
        text += ". WARNING: the surface is folded there and the label looks torn; choose a flatter place, or a smaller width"
    elif bend > 50:
        text += ". NOTE: it goes over an edge of {:.0f} degrees".format(bend)
    if not path:
        text += ". It has {:s}{:s}".format(looks, "" if args.get("background") else "; for a label or sticker of a colour behind them, give background")
    others = sum(other.data is obj.data for other in bpy.data.objects) - 1
    if others:
        text += ". {:d} more of the same shape have it too".format(others)
    if left:
        text += ". {:s} cannot carry it".format(", ".join(left))
    return text + note
