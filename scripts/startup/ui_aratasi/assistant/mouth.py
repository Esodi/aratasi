# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Mouths that open, with teeth and a tongue, and that move with what is said. The skin of a figure is made in one piece; the first time
its mouth has to open it is cut between the lips, and a hollow is put behind them. What was made on that skin before stays.

What the lips do comes out of the words and out of the sound itself: the letters say which shapes follow each other, and the
recording says when, so that it fits a person's own voice as well as one of the computer's.
"""

import heapq
import json
import math
import re
import unicodedata

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import acting, face, noises, skeleton
from .base import ToolError, one_line

TAG = "aratasi_mouth"  # On the skeleton: which points are the middle of the lips.
_INSIDE = "aratasi_inside"  # On the faces of the skin that are inside the mouth.
_LINE, _CORNER, _WIDE = 1.5729, -0.0893, 0.0202  # Where the lips meet, for a height of 1.75 m, as in person.py.
_HINGE = Vector((0.0, -0.002, 1.602))
_TWINS = ("mouth.L", "mouth.R", "cheek.L", "cheek.R", "lip top", "lip low")  # These lie on both jaws.

# From the lips inwards: how far back, how far up or down in the middle, how wide, and how much still moves with the lips.
_HOLLOW = ((0.0015, 0.0002, 1.0, 1.0), (0.0045, 0.0016, 1.01, 1.0), (0.0062, 0.006, 1.04, 0.85), (0.0072, 0.0125, 1.1, 0.4), (0.018, 0.0165, 1.2, 0.1),
           (0.034, 0.0165, 1.2, 0.0), (0.05, 0.013, 0.95, 0.0), (0.057, 0.006, 0.6, 0.0))


def twin(name):
    """The bone that does the same as ``name`` on the lower jaw."""
    word, dot, side = name.partition(".")
    return word + " jaw" + dot + side


# -----------------------------------------------------------------------------
# Opening the skin

def _between(form, points):
    """The edges of the skin from one corner of the mouth to the other, along where the lips meet, as a row of points."""
    form.verts.ensure_lookup_table()
    near = set(np.flatnonzero((np.abs(points[:, 0]) < _WIDE + 0.003) & (np.abs(points[:, 2] - _LINE) < 0.0045) & (points[:, 1] < -0.076) &
                              (points[:, 1] > -0.108)).tolist())
    if len(near) < 20:
        return []
    ends = [min(near, key=lambda i: np.linalg.norm(points[i] - (side * _WIDE, _CORNER, _LINE))) for side in (-1, 1)]
    best, before, todo, done = {ends[0]: 0.0}, {}, [(0.0, ends[0])], set()
    while todo:
        far, i = heapq.heappop(todo)
        if i in done:
            continue
        if i == ends[1]:
            break
        done.add(i)
        for edge in form.verts[i].link_edges:
            j = edge.other_vert(form.verts[i]).index
            if j not in near:
                continue
            off = ((points[i][2] + points[j][2]) / 2 - _LINE) / 0.0005
            new = far + float(np.linalg.norm(points[i] - points[j])) * (1 + off * off)
            if new < best.get(j, math.inf):
                best[j], before[j] = new, i
                heapq.heappush(todo, (new, j))
    if ends[1] not in before:
        return []
    row = [ends[1]]
    while row[-1] != ends[0]:
        row.append(before[row[-1]])
    row = row[::-1]
    side = [points[i][0] for i in row]  # At a corner it may go around the fold and come back: the mouth ends where it is widest.
    return row[side.index(min(side)):side.index(max(side)) + 1]


def _with_jaw(p, side):
    """How much each point goes along with the lower jaw. ``side`` is -1 for the upper and 1 for the lower lip, and no number elsewhere."""
    line = np.where(p[:, 1] < _CORNER, _LINE, _LINE + (p[:, 1] - _CORNER) / (_HINGE.y - _CORNER) * (_HINGE.z - _LINE))
    below = line - p[:, 2]
    side = np.where(np.isnan(side), np.where(below > 0, 1.0, -1.0), side)
    apart = np.sqrt(np.clip(1 - (p[:, 0] / _WIDE) ** 2, 0, 1)) * (p[:, 1] < _CORNER + 0.012)
    far = face._smooth(np.abs(below) / 0.017)
    held = 0.5 + 0.5 * side * (1 - (1 - apart) * (1 - far))
    return held * face._smooth((-p[:, 1] - 0.012) / 0.042) * face._smooth((p[:, 2] - 1.49) / 0.028) * face._smooth((0.085 - np.abs(p[:, 0])) / 0.02)


def _open(figure, scale):
    """Cut the skin between the lips and put a hollow behind them. Returns the two points in the middle of the lips and where they are."""
    mesh = figure.data
    groups = {name: (figure.vertex_groups.get(name) or figure.vertex_groups.new(name=name)).index for name in ("jaw", *map(twin, _TWINS), *_TWINS, "head")}
    if not mesh.materials:
        mesh.materials.append(None)
    inside = _slot(mesh)
    form = bmesh.new()
    try:
        form.from_mesh(mesh)
        points = skeleton._points(mesh) / scale
        row = _between(form, points)
        if len(row) < 12:
            raise ToolError("the lips of {:s} are not where they were made, so its mouth cannot open".format(one_line(figure.name)))
        line = points[row]
        for _ in range(4):  # Without the small steps of the net.
            line[1:-1] = (line[:-2] + 2 * line[1:-1] + line[2:]) / 4
        line[1:-1, 2] = _LINE + (line[1:-1, 2] - _LINE) * 0.2
        line[0, 2], line[-1, 2] = (points[row[0], 2] + _LINE) / 2, (points[row[-1], 2] + _LINE) / 2
        verts = [form.verts[i] for i in row]
        for vert, place in zip(verts, line):
            vert.co = Vector(place) * scale
        edges = [form.edges.get((a, b)) for a, b in zip(verts, verts[1:])]
        bmesh.ops.split_edges(form, edges=edges)
        rims = []  # From corner to corner, once along the upper and once along the lower lip.
        for edge in [e for e in verts[0].link_edges if e.is_boundary]:
            rim = [verts[0], edge.other_vert(verts[0])]
            while rim[-1] is not verts[-1] and len(rim) <= len(verts):
                rim.append(next(e.other_vert(rim[-1]) for e in rim[-1].link_edges if e.is_boundary and e.other_vert(rim[-1]) is not rim[-2]))
            rims.append(rim)
        if len(rims) != 2 or any(len(rim) != len(verts) or rim[-1] is not verts[-1] for rim in rims):
            raise ToolError("the mouth of {:s} cannot be opened: its lips were changed too much".format(one_line(figure.name)))
        lower, upper = sorted(rims, key=lambda rim: sum(f.calc_center_median().z for v in rim[1:-1] for f in v.link_faces) / sum(len(v.link_faces) for v in rim[1:-1]))

        # The hollow, ring by ring.
        held, mark = form.verts.layers.deform.verify(), form.faces.layers.int.get(_INSIDE) or form.faces.layers.int.new(_INSIDE)

        def arched(x):
            """How high the hollow is over its width: nothing at the corners, each of which may be nearer or further."""
            left, right = sorted((line[0, 0], line[-1, 0]))
            return np.sqrt(np.clip(1 - np.where(x < 0, x / min(left, -1e-6), x / max(right, 1e-6)) ** 2, 0, 1))
        round_ = arched(line[:, 0])
        # The points of the lips may lie close together near the corners; further in they are spread evenly, or faces without any area would be left.
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        even = np.stack([np.interp(np.linspace(0, far[-1], len(line)), far, line[:, axis]) for axis in range(3)], axis=1)
        round_even = arched(even[:, 0])
        rings, sides, stays = [(upper, lower)], {}, {}
        layer = [(vert, side) for one, side in ((upper, -1.0), (lower, 1.0)) for vert in one[1:-1]]
        beside = []
        for ring in range(9):  # What is beside the cut belongs to the lip it hangs on, whether it lies a little higher or lower.
            sides.update(layer)
            beside += [vert for vert, _side in layer] if 0 < ring < 4 else []
            layer = [(v, side) for vert, side in layer for v in (e.other_vert(vert) for e in vert.link_edges) if v not in sides and abs(v.co.x) < _WIDE * scale * 0.97]
        for _ in range(4):  # The cut was drawn straight; what is next to it must not lie folded over it.
            bmesh.ops.smooth_vert(form, verts=list(dict.fromkeys(beside)), factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        for number, (back, high, wide, with_lips) in enumerate(_HOLLOW, 1):
            new, inwards = [], min(number / 2, 1.0)
            course, arch = line + (even - line) * inwards, round_ + (round_even - round_) * inwards
            for up, before in ((1, upper), (-1, lower)):
                ring = []
                for i, first in enumerate(before):
                    if i in {0, len(before) - 1} and up == -1:
                        ring.append(new[0][i])
                        continue
                    at = course[i] * (wide, 1, 1) + (0, back, up * high * arch[i])
                    vert = form.verts.new(Vector(at) * scale)
                    stays[vert] = first, with_lips, 0.5 - 0.5 * up * float(arch[i])
                    ring.append(vert)
                new.append(ring)
            rings.append(tuple(new))
        fresh = []
        for which, one in enumerate((upper, lower)):
            edge = form.edges.get((one[1], one[2]))
            along = edge.link_loops[0].vert is one[1]  # The new faces go the other way round, so that they look into the mouth.
            for a, b in zip(rings, rings[1:]):
                for i in range(len(one) - 1):
                    corners = [a[which][i + 1], a[which][i], b[which][i], b[which][i + 1]]
                    fresh.append(form.faces.new(corners if along else corners[::-1]))
            if not which:
                last_along = along
        top, low = rings[-1]
        for i in range(len(top) - 1):
            corners = list(dict.fromkeys((top[i + 1], top[i], low[i], low[i + 1])))
            fresh.append(form.faces.new(corners if last_along else corners[::-1]))
        for one in fresh:
            one.smooth, one.material_index, one[mark] = True, inside, 1

        # What holds the skin: everything is shared out between the upper and the lower jaw.
        for vert, (first, with_lips, _share) in stays.items():
            for group, weight in first[held].items():
                vert[held][group] = weight * with_lips
            vert[held][groups["head"]] = vert[held].get(groups["head"], 0.0) + 1 - with_lips
        form.verts.index_update()
        everything = [v for v in form.verts if v.co.z > 1.485 * scale and v.co.z < 1.625 * scale and v.co.y < -0.01 * scale]
        places = np.array([v.co[:] for v in everything]) / scale
        lips = np.array([sides.get(v, np.nan) for v in everything])
        share = _with_jaw(places, lips)
        for i, vert in enumerate(everything):
            if vert in stays:
                share[i] = stays[vert][2]
        twins = {groups[name]: groups[twin(name)] for name in _TWINS}
        for vert, part in zip(everything, share.tolist()):
            if part < 0.002:
                continue
            weights, jaw = vert[held], 0.0
            for group, weight in list(weights.items()):
                if group in twins:
                    weights[twins[group]] = weight * part
                else:
                    jaw += weight * part
                weights[group] = weight * (1 - part)
            weights[groups["jaw"]] = jaw
        middle = min(range(1, len(upper) - 1), key=lambda i: abs(line[i, 0]))
        found = [upper[middle].index, lower[middle].index]
        form.to_mesh(mesh)
    finally:
        form.free()
    mesh.update()
    return found, float(line[middle, 1])


def _slot(mesh):
    """The number of the material of the inside of the mouth."""
    for number, material in enumerate(mesh.materials):
        if material is not None and _INSIDE in material:
            return number
    mesh.materials.append(_material("Inside of a mouth", (0.36, 0.075, 0.065), 0.55, 0.2))
    return len(mesh.materials) - 1


def _material(name, color, rough, deep):
    known = bpy.data.materials.get(name)
    if known is not None and _INSIDE in known:
        return known
    material = bpy.data.materials.new(name)
    material[_INSIDE] = True
    material.diffuse_color = (*color, 1.0)
    shader = next(node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Subsurface Weight"].default_value = deep
    shader.inputs["Subsurface Radius"].default_value = (1.0, 0.4, 0.25)
    shader.inputs["Subsurface Scale"].default_value = 0.002
    shader.inputs["Coat Weight"].default_value = 0.25 if rough < 0.3 else 0.07  # It is wet.
    shader.inputs["Coat Roughness"].default_value = 0.12
    return material


# -----------------------------------------------------------------------------
# Teeth and tongue

_UPPER = ((8.6, 10.5, 4.2), (6.6, 9.2, 4.0), (7.7, 10.2, 5.4), (7.0, 8.4, 8.0), (6.8, 8.0, 8.2), (10.0, 7.4, 10.0), (9.4, 7.0, 10.0))  # Width, height, depth.
_LOWER = ((5.3, 8.8, 3.8), (6.0, 9.2, 3.9), (6.9, 10.4, 5.2), (7.0, 8.6, 7.0), (7.1, 8.0, 7.6), (11.0, 7.4, 9.6), (10.4, 7.0, 9.4))


def _pillow(size, square, across=12, up=9):
    """A rounded block of a size: ``(points, faces)``; its lower end, at -z, is the cutting edge."""
    a, b = np.linspace(-math.pi, math.pi, across, endpoint=False), np.linspace(-math.pi / 2, math.pi / 2, up)

    def bent(v):
        return np.sign(v) * np.abs(v) ** square
    points = np.stack([np.outer(bent(np.cos(b)), bent(np.cos(a))), np.outer(bent(np.cos(b)), bent(np.sin(a))), np.outer(bent(np.sin(b)), np.ones(across))], axis=2)
    points = points.reshape(-1, 3) * np.array(size) / 2
    grid = np.arange(across * up).reshape(up, across)
    faces = np.stack([grid[:-1], np.roll(grid[:-1], -1, axis=1), np.roll(grid[1:], -1, axis=1), grid[1:]], axis=2).reshape(-1, 4)
    return points, faces


def _outwards(points, faces):
    """The faces turned so that they look out of what they go round."""
    a, b, c, d = (points[faces[:, i]] for i in range(4))
    volume = (np.einsum("ij,ij->i", a, np.cross(b, c)) + np.einsum("ij,ij->i", a, np.cross(c, d))).sum()
    return faces if volume > 0 else faces[:, ::-1]


def _row(sizes, wide, deep, upper):
    """A row of teeth in their gum, in millimetres from the front edge of the middle ones: ``(points, faces, how many of these are teeth)``."""
    turns = np.linspace(0, math.pi / 2, 200)
    arch = np.stack([wide * np.sin(turns), deep * (1 - np.cos(turns))], axis=1)
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(arch, axis=0), axis=1))])

    def on(at):
        x, y = np.interp(at, length, arch[:, 0]), np.interp(at, length, arch[:, 1])
        ahead = np.interp(at + 0.3, length, arch[:, 0]) - np.interp(at - 0.3, length, arch[:, 0]), np.interp(at + 0.3, length, arch[:, 1]) - np.interp(at - 0.3, length, arch[:, 1])
        return x, y, math.atan2(ahead[1], ahead[0])
    points, faces, count = [], [], 0
    at, sign = 0.0, 1 if upper else -1
    for number, (width, high, thick) in enumerate(sizes):
        x, y, turned = on(at + width / 2)
        at += width
        p, f = _pillow((width * 1.02, thick, high * 1.25), 0.45 if number < 3 else 0.55)
        edge = np.clip(0.5 - p[:, 2] / (high * 1.25), 0, 1)  # 1 at the cutting edge.
        if number < 3:
            p[:, 1] = p[:, 1] * (1 - 0.62 * edge) - thick * 0.16 * edge
            p[:, 0] *= 0.86 + 0.14 * edge if number < 2 else 1 - 0.42 * np.clip(edge - 0.6, 0, 1) / 0.4
        else:
            p[:, 2] += 0.7 * edge * np.cos(p[:, 0] / width * 4 * math.pi)  # The bumps of what chews.
        p[:, 2] += high * 0.625
        for side in (1, -1):
            c, s = math.cos(turned), math.sin(turned)
            q = np.stack([side * (x + p[:, 0] * c - (p[:, 1] + thick / 2) * s), y + p[:, 0] * s + (p[:, 1] + thick / 2) * c, sign * p[:, 2]], axis=1)
            points.append(q)
            faces.append(_outwards(q, f) + count)
            count += len(q)
    teeth = sum(len(f) for f in faces)
    ways = np.linspace(-at, at, 49)  # The gum: one long roll along the row.
    ring = np.linspace(0, 2 * math.pi, 12, endpoint=False)
    gum = []
    for way in ways:
        x, y, turned = on(abs(way))
        high = float(np.interp(abs(way), np.cumsum([s[0] for s in sizes]) - 4, [s[1] for s in sizes]))
        thick = float(np.interp(abs(way), np.cumsum([s[0] for s in sizes]) - 4, [s[2] for s in sizes]))
        out = np.sign(np.cos(ring)) * np.abs(np.cos(ring)) ** 0.7 * (thick / 2 + 0.7)
        side = 1 if way >= 0 else -1
        gum.append(np.stack([side * (x - (out + thick / 2) * math.sin(turned)), y + (out + thick / 2) * math.cos(turned), sign * (high + 3.2 + np.sin(ring) * 4.4)], axis=1))
    grid = np.arange(len(ways) * len(ring)).reshape(len(ways), -1)
    faces.append(_outwards(np.concatenate(gum), np.stack([grid[:-1], grid[1:], np.roll(grid[1:], -1, axis=1), np.roll(grid[:-1], -1, axis=1)], axis=2).reshape(-1, 4)) + count)
    return np.concatenate([*points, *gum]), np.concatenate(faces), teeth


def _thing(name, figure, points, faces, materials, second=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], faces.tolist())
    for material in materials:
        mesh.materials.append(material)
    if second is not None:
        mesh.polygons.foreach_set("material_index", (np.arange(len(faces)) >= second).astype(np.int32))
    mesh.update()
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    obj[_INSIDE] = figure.name
    for collection in figure.users_collection:
        collection.objects.link(obj)
    obj.matrix_world = figure.matrix_world.copy()
    return obj


def _fill(rig, figure, scale, front):
    """Teeth on both jaws, and the tongue."""
    enamel, flesh = _material("Teeth", (0.78, 0.71, 0.6), 0.22, 0.12), _material("Inside of a mouth", (0.36, 0.075, 0.065), 0.55, 0.2)
    narrow = 0.95 if figure.get("aratasi_kind") == 'WOMAN' else 1.0
    name = figure.name
    for sizes, wide, deep, upper, back, high, word, bone in ((_UPPER, 25.5 * narrow, 49.0, True, 0.0080, -0.0012, "upper", "head"),
                                                             (_LOWER, 23.0 * narrow, 47.0, False, 0.0106, -0.0004, "lower", "jaw")):
        points, faces, teeth = _row(sizes, wide, deep, upper)
        points = (points / 1000 + (0, front + back, _LINE + high)) * scale
        skeleton._to_bone(rig, _thing("{:s} {:s} teeth".format(name, word), figure, points, faces, (enamel, flesh), teeth), bone)
    points, faces = _pillow((31, 44, 11), 0.85, 24, 13)
    faces = _outwards(points, faces)
    along = np.clip(0.5 - points[:, 1] / 44, 0, 1)  # 1 at the tip.
    points[:, 0] *= 1 - 0.28 * along ** 2
    points[:, 2] = points[:, 2] * (1 - 0.45 * along) - 1.1 * np.exp(-(points[:, 0] / 3.0) ** 2) * (points[:, 2] > 0) - 2.0 * along ** 2
    points = (points / 1000 + (0, front + 0.0165 + 0.022, _LINE - 0.0065)) * scale
    skeleton._to_bone(rig, _thing(name + " tongue", figure, points, faces, (flesh,)), "tongue")


def give(rig):
    """A mouth that can open, for a figure that has none yet."""
    if TAG in rig:
        return json.loads(rig[TAG])
    face.give(rig)
    from . import likeness
    figure = skeleton.body(rig)
    with likeness.as_made(figure):
        return _given(rig, figure)


def _given(rig, figure):
    scale = float(figure.get("aratasi_scale", 1.0))
    keep = skeleton._at_rest(rig)
    try:
        lips, front = _open(figure, scale)
        data = rig.data
        with skeleton._only(rig):
            bpy.ops.object.mode_set(mode='EDIT')
            for name, head, tail, parent in (("jaw", _HINGE, Vector((0, -0.088, 1.54)), "head"), ("tongue", Vector((0, front + 0.052, _LINE - 0.012)), Vector((0, front + 0.02, _LINE - 0.009)), "jaw")):
                new = data.edit_bones.new(name)
                new.head, new.tail, new.parent = head * scale, tail * scale, data.edit_bones[parent]
                new.use_deform = name == "jaw"
                new.align_roll(Vector((0, 0, 1)))
            for name in _TWINS:
                old, new = data.edit_bones[name], data.edit_bones.new(twin(name))
                new.head, new.tail, new.roll, new.parent, new.use_deform = old.head, old.tail, old.roll, data.edit_bones["jaw"], True
            bpy.ops.object.mode_set(mode='OBJECT')
        for bone in rig.pose.bones:
            if skeleton.on_face(bone.name):
                bone.rotation_mode = 'QUATERNION'
        _fill(rig, figure, scale, front)
        for child in figure.children:  # What grows on the lips and the chin holds on to the new points.
            if child.type == 'CURVES' and "skin_point" in child.data.attributes:
                skeleton.bind(child, figure)
        rig[TAG] = json.dumps({"lips": lips})
    finally:
        skeleton._put_back(rig, keep)
    return json.loads(rig[TAG])


def apart(rig, frame):
    """How far the lips are apart in the middle at a frame, in metres."""
    top, low = json.loads(rig[TAG])["lips"]
    points = acting._skin_at(rig, frame)
    return float(np.linalg.norm(np.asarray(points[top], float) - np.asarray(points[low], float)))


# -----------------------------------------------------------------------------
# From words to shapes

# How far the jaw opens in degrees; where the corners go (outwards, forward, up) and the lips (forward, up), in thousandths of a metre;
# the tongue (forward, and its tip up in degrees). Then how long it usually takes, and what it sounds like: loud, and how hissing.
SHAPES = {
    'REST': (0.0, (0, 0, 0), (0, 0), (0, 0), (0, 0), 1.0, 0.0, 0.0),
    'A': (6.8, (0.6, 0, -0.6), (0, 0.5), (0, -0.5), (0, -4), 2.0, 1.0, 0.05),
    'E': (4.8, (2.4, -0.9, 0.4), (0, 0.6), (0, -0.4), (1, 0), 1.8, 0.95, 0.1),
    'I': (2.4, (3.8, -1.5, 0.9), (0, 0.6), (0, -0.7), (1, 5), 1.7, 0.8, 0.15),
    'O': (4.8, (-4.4, 2.0, 0), (2.4, 0.5), (2.4, -0.5), (-2, -3), 1.9, 0.95, 0.03),
    'U': (2.3, (-6.2, 2.8, 0), (3.4, 0.2), (3.2, -0.2), (-2, 0), 1.6, 0.75, 0.03),
    'UH': (3.6, (0, 0, 0), (0.3, 0.3), (0.3, -0.3), (0, 0), 1.2, 0.85, 0.05),
    'M': (0.0, (0, -0.2, 0), (-0.4, -0.5), (-0.4, 0.7), (0, 0), 1.0, 0.35, 0.03),
    'P': (0.0, (0, -0.2, 0), (-0.4, -0.5), (-0.4, 0.7), (0, 0), 0.9, 0.05, 0.1),
    'F': (1.5, (0.6, -0.3, 0), (0, 0.9), (-2.0, 1.6), (0, 0), 1.1, 0.25, 0.6),
    'TH': (2.4, (0.8, 0, 0), (0, 0.5), (0, -0.6), (9, 6), 1.0, 0.3, 0.4),
    'L': (2.6, (0.6, 0, 0), (0, 0.4), (0, -0.5), (2, 15), 0.9, 0.55, 0.08),
    'T': (1.9, (0.8, 0, 0), (0, 0.4), (0, -0.6), (2, 14), 0.8, 0.15, 0.4),
    'S': (1.3, (1.6, -0.5, 0.2), (0, 0.6), (0, -0.8), (1, 6), 1.1, 0.35, 0.95),
    'SH': (1.9, (-2.6, 1.6, 0), (2.0, 0.9), (2.2, -0.9), (0, 5), 1.2, 0.4, 0.8),
    'R': (2.2, (-2.4, 1.1, 0), (1.3, 0.3), (1.3, -0.3), (-2, 8), 1.0, 0.55, 0.05),
    'K': (2.6, (0.4, 0, 0), (0, 0.3), (0, -0.3), (-3, -4), 0.8, 0.15, 0.25)}
_VOWELS = {'A', 'E', 'I', 'O', 'U', 'UH'}
_PARTS = ("jaw", "mouth", "lip top", "lip low", "tongue")
# How much each shape insists on its own, for each of these parts; what does not takes on the shape of its neighbours.
_INSISTS = {**{v: (1.0, 1.0, 1.0, 1.0, 1.0) for v in _VOWELS}, 'O': (1.0, 2.0, 2.0, 2.0, 1.0), 'U': (1.0, 2.5, 2.5, 2.5, 1.0), 'UH': (0.7, 0.4, 0.4, 0.4, 0.5),
            'M': (6.0, 0.3, 6.0, 6.0, 0.2), 'P': (6.0, 0.3, 6.0, 6.0, 0.2), 'F': (2.0, 0.4, 2.5, 4.0, 0.2), 'TH': (1.0, 0.2, 0.3, 0.3, 4.0), 'L': (0.5, 0.15, 0.2, 0.2, 2.5),
            'T': (0.6, 0.15, 0.2, 0.2, 2.5), 'S': (1.5, 0.4, 0.4, 0.5, 1.5), 'SH': (1.2, 1.4, 1.6, 1.6, 1.0), 'R': (0.6, 0.7, 0.7, 0.7, 1.0), 'K': (0.4, 0.1, 0.1, 0.1, 1.5),
            'REST': (1.5, 1.0, 1.0, 1.0, 1.0)}

_KNOWN = {  # Words that are not said as they are written.
    "the": "TH UH", "a": "UH", "i": "A I", "one": "U UH L", "once": "U UH L S", "you": "I U", "your": "I O R", "was": "U UH S", "of": "UH F", "to": "T U", "two": "T U", "do": "T U",
    "who": "U", "said": "S E T", "are": "A R", "have": "E F", "there": "TH E R", "their": "TH E R", "what": "U UH T", "come": "K UH M", "some": "S UH M", "love": "L UH F",
    "they": "TH E I", "were": "U R", "where": "U E R", "here": "I R", "eye": "A I", "eyes": "A I S", "hour": "A U R", "our": "A U R", "people": "P I P L", "know": "L O U",
    "now": "L A U", "how": "A U", "down": "T A U L", "so": "S O U", "go": "K O U", "no": "L O U", "all": "O L", "world": "U R L T", "word": "U R T", "words": "U R T S",
    "my": "M A I", "by": "P A I", "why": "U A I", "be": "P I", "he": "I", "she": "SH I", "we": "U I", "me": "M I", "is": "I S", "his": "I S", "as": "E S", "has": "E S",
    "this": "TH I S", "beautiful": "P I U T I F L", "water": "U O T R", "great": "K R E I T", "find": "F A I L T", "kind": "K A I L T", "mind": "M A I L T", "child": "SH A I L T",
    "wild": "U A I L T", "behind": "P I A I L T", "give": "K I F", "live": "L I F", "move": "M U F", "machine": "M UH SH I L", "sure": "SH U R", "through": "TH R U"}
_SPELT = [  # The longest first. A row beginning with ^ only at the beginning of a word, one ending with $ only at its end.
    ("eigh", "E I"), ("ough", "O"), ("augh", "O"), ("tion", "SH UH L"), ("sion", "SH UH L"), ("igh", "A I"), ("tch", "SH"), ("sch", "S K"), ("ture$", "SH R"), ("^kn", "L"), ("^gn", "L"),
    ("^wr", "R"), ("^wh", "U"), ("dge", "SH"), ("sh", "SH"), ("ch", "SH"), ("ph", "F"), ("th", "TH"), ("gh", ""), ("ck", "K"), ("ng", "K"), ("qu", "K U"), ("ee", "I"), ("ea", "I"), ("ie", "I"),
    ("ei", "I"), ("ey", "I"), ("oo", "U"), ("ou", "A U"), ("ow$", "O U"), ("ow", "A U"), ("oa", "O U"), ("oe", "O U"), ("oi", "O I"), ("oy", "O I"), ("ai", "E I"), ("ay", "E I"),
    ("au", "O"), ("aw", "O"), ("ew", "U"), ("ue", "U"), ("ui", "U"), ("er", "UH R"), ("ir", "UH R"), ("ur", "UH R"), ("ar", "A R"), ("or", "O R"), ("ed$", "T"), ("es$", "S"), ("^y", "I"),
    ("y", "I"), ("ce", "S E"), ("ci", "S I"), ("ge", "SH E"), ("a", "E"), ("e", "E"), ("i", "I"), ("o", "O"), ("u", "UH"), ("b", "P"), ("p", "P"), ("m", "M"), ("f", "F"), ("v", "F"), ("w", "U"),
    ("s", "S"), ("z", "S"), ("x", "K S"), ("c", "K"), ("k", "K"), ("g", "K"), ("q", "K"), ("j", "SH"), ("r", "R"), ("l", "L"), ("n", "L"), ("t", "T"), ("d", "T"), ("h", "")]
_SPELT.sort(key=lambda row: -len(row[0].strip("^$")))
_LONG = {"a": "E I", "e": "I", "i": "A I", "o": "O U", "u": "U"}


def shapes_of(word):
    """The shapes a mouth goes through for a word, read off its letters as in English. Nothing, for letters that are not known."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", word.lower().replace("\u2019", "'")) if c.isalpha() and ord(c) < 128)
    if not plain:
        return []
    if plain in _KNOWN:
        return _KNOWN[plain].split()
    if plain[-1] == "y" and not set(plain) & set("aeiou"):  # "sky", "fly"
        return shapes_of(plain[:-1] + "m")[:-1] + ['A', 'I']
    found, i = [], 0
    ends_mute = re.search(r"[aeiouy][a-z]*[^aeiouy]e$", plain) is not None
    while i < len(plain):
        if ends_mute and i == len(plain) - 1:
            break
        if ends_mute and i == len(plain) - 3 and plain[i] in _LONG and (i == 0 or plain[i - 1] not in "aeiou"):  # "made", "time", "home"
            found += _LONG[plain[i]].split()
            i += 1
            continue
        for letters, said in _SPELT:
            bare = letters.strip("^$")
            if plain.startswith(bare, i) and (letters[0] != "^" or i == 0) and (letters[-1] != "$" or i + len(bare) == len(plain)):
                if bare in {"ce", "ci", "ge"}:
                    bare, said = bare[0], said.split()[0]
                found += said.split()
                i += len(bare)
                break
        else:
            i += 1
    return [shape for i, shape in enumerate(found) if i == 0 or shape != found[i - 1]] or ['UH']


def _heard(x):
    """For every hundredth of a second how loud it is and how hissing, both from 0 to 1."""
    wide, hop = noises.RATE // 40, noises.RATE // 100
    rows = max(len(x) // hop, 1)
    x = np.pad(x, (wide // 2, wide))
    power = np.abs(np.fft.rfft(x[np.arange(wide)[None] + hop * np.arange(rows)[:, None]] * np.hanning(wide))) ** 2
    f = np.fft.rfftfreq(wide, 1 / noises.RATE)
    voice, hiss = power[:, (f > 90) & (f < 3000)].sum(axis=1), power[:, (f >= 3500) & (f < 11000)].sum(axis=1)
    loud = np.sqrt(voice)
    return np.clip(loud / max(float(np.quantile(loud, 0.95)), 1e-9), 0, 1.2) ** 0.6, hiss / (voice + hiss + 1e-3 * float(voice.max()) + 1e-12)


def _laid(shapes, loud, hiss):
    """Where in a word each of its shapes begins, in rows of ``loud``: what is loud goes to the vowels, what hisses to S and F."""
    many, long_ = len(shapes), len(loud)
    if long_ < many:
        return [i * long_ / many for i in range(many + 1)]
    usual = np.array([SHAPES[s][5] for s in shapes])
    usual = usual / usual.sum() * long_
    peak = max(float(loud.max()), 1e-6)
    best, back = np.full(long_ + 1, np.inf), []
    best[0] = 0.0
    lengths = np.arange(long_ + 1)[None] - np.arange(long_ + 1)[:, None]  # From the row to the column.
    for i, shape in enumerate(shapes):
        cost = 1.6 * (loud / peak - SHAPES[shape][6]) ** 2 + 1.2 * (hiss - SHAPES[shape][7]) ** 2
        total = np.concatenate([[0], np.cumsum(cost)])
        way = best[:, None] + total[None] - total[:, None] + 0.35 * usual[i] * np.log(np.maximum(lengths, 1) / usual[i]) ** 2
        way[lengths < 1] = np.inf
        back.append(way.argmin(axis=0))
        best = way.min(axis=0)
    cuts = [long_]
    for row in reversed(back):
        cuts.append(int(row[cuts[-1]]))
    return cuts[::-1]


def said(x, words):
    """
    What the mouth does for a recording, as ``[from, to, shape, how far]`` in seconds. Without known words it opens and closes with
    how loud it is.
    """
    x = np.asarray(x, float)
    x = x.mean(axis=1) if x.ndim == 2 else x
    loud, hiss = _heard(x)
    found = []
    if not words:
        words = [[a / 100, b / 100, ""] for a, b in _syllables(loud)]
    usual = float(np.median(loud[loud > 0.25])) if (loud > 0.25).any() else 1.0
    for a, b, word in words:
        first, last = int(a * 100), min(max(int(round(b * 100)), int(a * 100) + 2), len(loud))
        if last - first < 1:
            continue
        shapes = shapes_of(word)
        cuts = []
        if shapes:
            cuts = _laid(shapes, loud[first:last], hiss[first:last])
        else:  # A number, or letters that are not known.
            for one, other in _syllables(loud[first:last]):
                shapes += ['K', 'E' if hiss[first + one:first + other].mean() > 0.12 else 'A']
                cuts += [one, one + (other - one) * 0.25]
            cuts.append(last - first)
        for shape, one, other in zip(shapes, cuts, cuts[1:]):
            part = loud[first + int(one):max(first + int(math.ceil(other)), first + int(one) + 1)]
            much = float(np.clip((part.max() / usual) if len(part) else 1.0, 0.55, 1.3)) if shape in _VOWELS else 1.0
            found.append([round((first + one) / 100, 3), round((first + other) / 100, 3), shape, round(much, 2)])
    return found


def _syllables(loud):
    """The stretches between the dips of the voice, in rows."""
    calm = np.convolve(loud, np.hanning(9) / np.hanning(9).sum(), "same")
    found, start = [], None
    for i, value in enumerate(calm):
        dip = 0 < i < len(calm) - 1 and calm[i - 1] > value <= calm[i + 1] and value < 0.75 * calm[max(i - 12, 0):i + 13].max()
        if start is None:
            start = i if value > 0.2 else None
        elif value <= 0.2 or dip and i - start > 7:
            found.append((start, i))
            start = i if value > 0.2 else None
    if start is not None:
        found.append((start, len(calm)))
    return found or [(0, len(loud))]


def level(lines, frames, rate):
    """
    What the parts of the mouth do at each frame: ``{part: rows of three}``, and the frames at which the lips have to be closed.
    ``lines`` are ``(first frame, what said() found)``.
    """
    now = {part: np.zeros((len(frames), 3)) for part in (*_PARTS, "speaks")}
    shut = []
    for first, rows in lines:
        if not rows:
            continue
        marks, end = [], None  # Middle, half its length, shape, how far.
        for a, b, shape, much in rows:
            if end is None or a - end > 0.16:  # It closes in a pause, and is on its way before the first sound.
                marks += [] if end is None else [(end + 0.09, 0.03, 'REST', 1.0)]
                marks.append((a - 0.13 if end is None or a - end > 0.3 else a - 0.06, 0.03, 'REST', 1.0))
            marks.append(((a + b) / 2, (b - a) / 2, shape, much))
            end = b
        marks.append((end + 0.12, 0.05, 'REST', 1.0))
        middle, half = np.array([m[0] for m in marks]), np.array([m[1] for m in marks])
        goal = np.zeros((len(marks), len(_PARTS), 3))
        for i, (_m, _h, shape, much) in enumerate(marks):
            jaw, corner, top, low, tongue = SHAPES[shape][:5]
            goal[i] = [(jaw * much, 0, 0), np.array(corner) * (0.6 + 0.4 * much), (0, *top), (0, *low), (0, *tongue)]
        insists = np.array([_INSISTS[m[2]] for m in marks])
        when = (np.asarray(frames, float) - first) / rate
        mine = np.flatnonzero((when > middle[0] - 0.03) & (when < middle[-1] + 0.05))
        off = np.maximum(np.abs(when[mine][:, None] - middle[None]) - 0.55 * half[None], 0)
        near = np.exp(-(off / 0.042) ** 1.4)
        for i, (at, h, shape, _much) in enumerate(marks):
            if shape in {'M', 'P', 'F'} and len(mine):
                k = int(np.abs(when[mine] - at).argmin())
                if abs(when[mine][k] - at) <= max(h, 0.55 / rate) + 0.5 / rate:
                    near[k] *= 0.02  # One picture at least shows the lips closed, however fast it is said.
                    near[k, i] = 1.0
                    if shape != 'F':
                        shut.append(int(frames[mine[k]]))
        now["speaks"][mine, 0] = np.clip(near[:, [m[2] != 'REST' for m in marks]].sum(axis=1), 0, 1)
        for p, part in enumerate(_PARTS):
            share = near * insists[None, :, p] + 1e-9
            now[part][mine] = (share[:, :, None] * goal[None, :, p]).sum(axis=1) / share.sum(axis=1)[:, None]
    return now, sorted(set(shut))


# -----------------------------------------------------------------------------
# Going along with what is said in the film

def lines_of(rig):
    """What this figure says in the film: ``(strip, what is known of it)``."""
    from . import mixing
    figure = skeleton.body(rig)
    names = {rig.name} | ({figure.name} if figure is not None else set())
    return [(strip, how) for strip, how in mixing.ours() if how["role"] == 'SPEECH' and how.get("who") in names]


def _figures():
    from . import mixing
    found = []
    for name in {how.get("who") for _strip, how in mixing.ours() if how["role"] == 'SPEECH'}:
        thing = bpy.context.scene.objects.get(name or "")
        if thing is not None and (skeleton.LANDMARKS in thing or skeleton.of(thing) is not None):
            found.append(thing)
    return found


def follow():
    """Let the mouths of all figures do what is heard of them now. Returns ``{figure: (degrees, frames at which its lips close)}`` of what is new."""
    from . import mixing
    scene, changed = bpy.context.scene, {}
    rate = mixing.rate()
    talkers = _figures()
    quiet = [rig for rig in scene.objects if rig.type == 'ARMATURE' and TAG in rig and face.TAG in rig and json.loads(rig[face.TAG]).get("said") and not lines_of(rig)]
    for thing in talkers:
        rig = skeleton.of(thing) or skeleton.give(thing)[0]
        lines = lines_of(rig)
        kept = json.loads(rig[face.TAG]) if face.TAG in rig else {}
        known = {row[0]: row for row in kept.get("said", [])}
        fresh = []
        for strip, how in lines:
            sign = [round(how["seconds"], 2), how.get("text", ""), how.get("loud"), len(how.get("words") or [])]
            old = known.get(strip.name)
            if old is not None and old[2] == sign:
                rows = old[3]
            else:  # It begins between two frames, and the file with a little silence before that.
                rows = said(mixing.samples_of(strip)[int(round((how["first"] - math.floor(how["first"] + 1e-6)) / rate * noises.RATE)):], how.get("words"))
            fresh.append([strip.name, how["first"], sign, rows])
        if TAG in rig and fresh == kept.get("said"):
            continue
        give(rig)
        kept = json.loads(rig[face.TAG])
        kept["said"] = fresh
        last = max(row[1] + (row[3][-1][1] if row[3] else 0) * rate for row in fresh)
        face.rebuild(rig, kept, max(int(math.ceil(last)) + 4, scene.frame_end))
        frames = np.arange(int(min(row[1] for row in fresh)) - 4, int(last) + 6)
        now, shut = level([(row[1], row[3]) for row in fresh], frames, rate)
        changed[(skeleton.body(rig) or rig).name] = rig, int(frames[now["jaw"][:, 0].argmax()]), shut
    for rig in quiet:
        kept = json.loads(rig[face.TAG])
        kept["said"] = []
        face.rebuild(rig, kept, scene.frame_end)
    return changed


def told(changed):
    """That in words, measured on the skin."""
    lines = []
    keep = bpy.context.scene.frame_current
    for name, (rig, widest, shut) in changed.items():
        wide = apart(rig, widest) * 1000
        words = "The mouth of {:s} moves with the words: open up to {:.0f} mm (frame {:d})".format(one_line(name), wide, widest)
        if shut:
            some = shut if len(shut) <= 3 else [shut[0], shut[len(shut) // 2], shut[-1]]
            left = max(apart(rig, frame) for frame in some) * 1000
            words += ", lips closed on M, B and P at frame{:s} {:s}".format("" if len(shut) == 1 else "s", ", ".join(map(str, shut[:12])) + (" and others" if len(shut) > 12 else ""))
            if left > 1.2:
                words += " (WARNING: {:.1f} mm stay open)".format(left)
        lines.append(words + ".")
    bpy.context.scene.frame_set(keep)
    return " ".join(lines)
