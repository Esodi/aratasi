# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What makes a surface believable from close by: single strands of hair, and skin with pores, fine
lines, redness, freckles, moles and pimples, all at the size they really have.
"""

import json

import bpy
import numpy as np

from ..materials import hex_color
from . import folds, haircuts, human
from .base import ToolError, find_mesh, one_line

_SKIN, COAT = "aratasi_skin", "aratasi_coat"
MOST_STRANDS = 150000
MOST_FUR = 400000  # On a body from form_body, which has far more skin than a head.

# kind: strands, length, thickness at the root, how far it lies down (0 stands up), curl, clumps, spread of length, points
_HAIR = {
    'SCALP': (60000, 0.05, 0.00008, 0.75, 0.15, 0.35, 0.25, 8),
    'EYEBROWS': (850, 0.009, 0.0001, 0.93, 0.1, 0.1, 0.3, 6),
    'LASHES': (260, 0.0078, 0.00006, 0.0, 0.0, 0.25, 0.3, 7),
    'BEARD': (9000, 0.012, 0.0001, 0.6, 0.35, 0.2, 0.35, 6),
    'STUBBLE': (9000, 0.0012, 0.00009, 0.45, 0.0, 0.0, 0.4, 3),
    'BODY': (6000, 0.012, 0.00005, 0.75, 0.2, 0.0, 0.5, 5),
    'FUR': (60000, 0.03, 0.00006, 0.6, 0.1, 0.3, 0.3, 6),
    'GRASS': (20000, 0.12, 0.0025, 0.25, 0.1, 0.1, 0.5, 5),
}


def _surface(obj, more=None):
    """Corners, normals and areas of the triangles of the mesh as it is seen, in the object's own space."""
    from . import forms
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        if not count:
            raise ToolError("{:s} has no surface for hair to grow on".format(one_line(obj.name)))
        points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", points)
        normals = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("normal", normals)
        corners = np.empty(count * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
        if more is not None:  # What the skin itself knows about its coat.
            for name, field, size in ((forms.FUR, "value", 1), (forms.FLOW, "vector", 3), (forms.COAT, "color", 4)):
                attribute = mesh.attributes.get(name)
                if attribute is None or attribute.domain != 'POINT':
                    more.clear()
                    break
                values = np.empty(len(mesh.vertices) * size, dtype=np.float32)
                attribute.data.foreach_get(field, values)
                more[name] = values.reshape(-1, size)[corners.reshape(-1, 3)]
        areas = np.empty(count, dtype=np.float32)
        mesh.loop_triangles.foreach_get("area", areas)
        inside = mesh.attributes.get("aratasi_inside")
        if inside is not None and inside.domain == 'FACE':  # Nothing grows inside a mouth.
            hidden, whose = np.empty(len(mesh.polygons), dtype=np.int32), np.empty(count, dtype=np.int32)
            inside.data.foreach_get("value", hidden)
            mesh.loop_triangles.foreach_get("polygon_index", whose)
            areas[hidden[whose] != 0] = 0
    finally:
        evaluated.to_mesh_clear()
    corners = corners.reshape(-1, 3)
    return points.reshape(-1, 3)[corners], normals.reshape(-1, 3)[corners], areas


def _marks(obj):
    marks = obj.get("aratasi_landmarks")
    return ({key: np.array(list(value)) for key, value in marks.items()}, obj.get("aratasi_scale", 1.0)) if marks is not None else (None, 1.0)


def _where(obj, kind, args, middles, facing):
    """How much hair grows at each triangle, from 0 to 1."""
    if "around" in args:
        centre = np.array(obj.matrix_world.inverted() @ _vector(args["around"]))
        radius = args.get("radius", 0.05) / max(obj.matrix_world.median_scale, 1e-9)
        return np.clip((radius - np.linalg.norm(middles - centre, axis=1)) / (radius * 0.15), 0, 1)
    if "above" in args:
        world = middles @ np.array(obj.matrix_world.to_3x3()).T + np.array(obj.matrix_world.translation)
        return (world[:, 2] > args["above"]).astype(np.float32)
    marks, scale = _marks(obj)
    if kind in {'FUR', 'GRASS'}:
        return np.ones(len(middles), dtype=np.float32) if kind == 'FUR' else np.clip(facing[:, 2] * 3 - 1, 0, 1)
    if marks is None:
        raise ToolError("{:s} has no landmarks, so say where the hair grows: around (a point) and radius, or above (a height). A figure from "
                        "add_person knows its own places".format(one_line(obj.name)))
    p = middles / scale
    side = np.abs(p[:, 0])

    def soft(value, width):
        return np.clip(value / width, 0, 1)
    if kind == 'SCALP':
        return soft(haircuts.hairline(p, args.get("style", ""), haircuts.top_of_ears(p)), 0.009) * (1 + np.exp(-(((p - haircuts.CROWN) / 0.024) ** 2).sum(axis=1)))  # Closest where it parts to all sides.
    if kind == 'EYEBROWS':
        along = (side - 0.0095) / 0.041
        height = 1.6645 + 0.0052 * np.sin(np.clip(along, 0, 1) * 2.3) - 0.001 * along
        thick = 0.005 * (1 - 0.6 * np.clip(along, 0, 1) ** 1.5)
        return ((along > 0) & (along < 1) & (p[:, 1] < -0.04)) * soft(thick - np.abs(p[:, 2] - height), 0.0015)
    if kind in {'BEARD', 'STUBBLE'}:
        upper = np.interp(side, [0.0, 0.02, 0.03, 0.05, 0.062, 0.08], [1.553, 1.558, 1.565, 1.58, 1.615, 1.64])
        beard = soft(upper - p[:, 2], 0.008) * soft(p[:, 2] - 1.515, 0.01) * soft(0.012 - p[:, 1], 0.02)
        lip = soft(0.026 - side, 0.006) * soft(p[:, 2] - 1.5815, 0.0015) * soft(1.594 - p[:, 2], 0.002) * (p[:, 1] < -0.07)
        beard = beard * ((side ** 2 + (p[:, 1] + 0.01) ** 2) < 0.0076)  # Not on the shoulders.
        return np.maximum(beard, lip)
    if kind == 'BODY':
        arms = (side > 0.3) & (p[:, 2] > 0.96) & (p[:, 2] < 1.3)
        return (arms | ((p[:, 2] > 0.13) & (p[:, 2] < 0.75) & (side < 0.25))).astype(np.float32) * 0.8
    raise ToolError("hair of this kind needs around and radius")


def _vector(value):
    from mathutils import Vector
    return Vector(value)


def _color(text):
    try:
        return hex_color(text)[:3]
    except ValueError as ex:
        raise ToolError(str(ex)) from None


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _lashes(obj, count, length, random):
    """Roots along the edges of the lids, and which way each lash goes."""
    marks, scale = _marks(obj)
    if marks is None:
        raise ToolError("lashes need a figure from add_person")
    along = random.random(count) * 2 - 1
    side = np.where(random.random(count) < 0.5, 1.0, -1.0)
    upper = random.random(count) < 0.68
    from . import face
    centre, ball = face._EYE * scale, face._BALL * scale
    lids = face._opening(face._Skin(obj.data).near(centre, 0.034 * scale), centre, ball)
    if lids is None:
        raise ToolError("the eyes of {:s} are not where they were made, so its lids are not known. Say where: around (a point) and radius".format(one_line(obj.name)))
    across, top, low = lids
    open_ = across[np.flatnonzero(top - low > 2.0)]
    kernel = np.array((1, 2, 3, 2, 1)) / 9  # Without the small steps of the skin.
    top, low = (np.convolve(np.pad(edge, 2, mode="edge"), kernel, mode="valid") for edge in (top, low))
    x = (open_[0] + open_[-1]) / 2 + (open_[-1] - open_[0]) / 2 * along
    angle = np.radians(np.where(upper, np.interp(x, across, top) + 2.5, np.interp(x, across, low) - 2.5))
    out = np.sqrt(np.maximum((ball + 0.0012 * scale) ** 2 - x ** 2, 1e-9))
    root = np.stack([(centre[0] + x) * side, centre[1] - np.cos(angle) * out, centre[2] + np.sin(angle) * out], axis=1)
    way = np.stack([side * (0.55 * along), np.full(count, -1.0), np.where(upper, -0.05, -0.5)], axis=1)
    way = _unit(way + random.normal(0, 0.09, (count, 3)))
    bend = np.stack([np.zeros(count), np.zeros(count), np.where(upper, 1.0, -0.25)], axis=1)
    return root, way, bend, np.where(upper, 1.0, 0.5) * length


def _in_locks(root, leaders, cell):
    """Which of the leaders each strand stands nearest to. Strands within a cell share theirs, which is much quicker than asking for each strand."""
    from mathutils.kdtree import KDTree
    tree = KDTree(len(leaders))
    for i, place in enumerate(root[leaders]):
        tree.insert(place, i)
    tree.balance()
    _cells, first, where = np.unique(np.floor(root / max(cell, 1e-6)).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    return np.array([tree.find(root[i])[1] for i in first])[where.ravel()]


def _grown(obj, kind, args, random, known):
    """The points of all strands, ``(strands, points, 3)``, in the object's own space."""
    from . import forms
    count, length, _thick, lie, curl, clump, spread, steps = _HAIR[kind]
    style = args.get("style")
    if style and (kind != 'SCALP' or _marks(obj)[0] is None):
        raise ToolError("style is a haircut, for SCALP on a figure from add_person")
    if style:
        count = haircuts._CUTS[style][0]
    coat = {} if kind == 'FUR' and forms.KEPT in obj and "around" not in args and "above" not in args else None
    if coat is not None:
        count, lie = 220000, 0.8
    count = min(int(args.get("count", count)), MOST_STRANDS if coat is None else MOST_FUR)
    if count < 1:
        raise ToolError("count must be at least 1")
    size = max(obj.matrix_world.median_scale, 1e-9)
    length = args.get("length", length) / size
    lie, curl, clump = args.get("lie_down", lie), args.get("curl", curl), args.get("clump", clump)
    falls = kind == 'SCALP' and "around" not in args and _marks(obj)[0] is not None and length * size > 0.095
    if falls:  # Long hair needs more points to lie round a head.
        steps = int(np.clip(8 + length * size / 0.022, 12, 34))
    t = np.linspace(0, 1, steps, dtype=np.float32)[None, :, None]
    if kind == 'LASHES' and "around" not in args:
        root, way, bend, long = _lashes(obj, count, length, random)
        long = (long * (1 - spread * random.random(count)))[:, None, None]
        return _as_long(root[:, None] + way[:, None] * long * t + bend[:, None] * long * 0.55 * t ** 2, long)
    corners, normals, areas = _surface(obj, coat)
    middles, facing = corners.mean(axis=1), _unit(normals.mean(axis=1))
    weight = areas * _where(obj, kind, args, middles, facing)
    if coat:  # Short hair stands closer than long hair, and none grows on a nose.
        each = coat[forms.FUR][:, :, 0].mean(axis=1)
        longest = float(each.max())
        if longest <= 0:
            raise ToolError("no part of {:s} has fur. Give its forms fur, a length in metres, with form_body".format(one_line(obj.name)))
        usual = float(np.average(each, weights=areas * (each > 0) + 1e-12))
        weight = weight * (each > min(longest * 0.03, 0.002 / size)) * np.clip(usual / np.maximum(each, 1e-9), 0.5, 2.5) ** 0.5 * np.clip(each / usual / 3, 1, 5)
        steps = 5 if longest * size < 0.1 else 10
        t = np.linspace(0, 1, steps, dtype=np.float32)[None, :, None]
    if weight.sum() <= 0:
        raise ToolError("there is no surface where this hair should grow")
    chosen = random.choice(len(weight), count, p=weight / weight.sum())
    a, b = np.sqrt(random.random(count)), random.random(count)
    share = np.stack([1 - a, a * (1 - b), a * b], axis=1)[:, :, None]
    root = (corners[chosen] * share).sum(axis=1)
    normal = _unit((normals[chosen] * share).sum(axis=1))
    if coat:
        length = (coat[forms.FUR][chosen] * share).sum(axis=1)[:, 0] * (args["length"] / size / longest if "length" in args else 1.0)
        known["coat"] = (coat[forms.COAT][chosen] * share).sum(axis=1)
        if "lie_down" not in args:  # A short coat is sleek.
            lie = np.interp(length * size, [0.006, 0.03], [0.93, 0.78])[:, None]
        # A coat is made of locks that lie a little differently and are not equally light. From further away that is all one sees of it.
        leaders = random.choice(count, max(1, count // 60), replace=False)
        nearest = _in_locks(root, leaders, float(np.median(length)) * 0.1)
        from mathutils import noise
        wide = float(np.ptp(root, axis=0).max()) / 14
        broad = np.array([noise.noise(place / wide) for place in root[leaders].astype(np.float64)])
        shade = np.clip(random.normal(1.0, 0.17, len(leaders)) * (1 + 0.28 * broad), 0.55, 1.5)
        known["coat"] = np.concatenate([np.clip(known["coat"][:, :3] * shade[nearest][:, None], 0, 1), known["coat"][:, 3:]], axis=1)
        askew = random.normal(0, 0.16, (len(leaders), 3))[nearest]
        lie = np.clip(lie + random.normal(0, 0.035, len(leaders))[nearest][:, None], 0, 0.97)
    marks, scale = _marks(obj)
    if style:
        most = haircuts.MOST_POINTS // haircuts._CUTS[style][2]
        if count > most:
            root, normal, count = root[:most], normal[:most], most
        strands, known["fine"] = haircuts.grow(
            style, root / scale, normal, corners / scale, random, length=args["length"] / size / scale if "length" in args else None, parting=args.get("parting"),
            fringe=bool(args.get("fringe")), curl=args.get("curl"), clump=args.get("clump"), frizz=args.get("frizz", 0.1))
        return strands * scale

    down = np.array(obj.matrix_world.to_3x3().inverted() @ _vector((0, 0, -1)), dtype=np.float32)
    down /= max(np.linalg.norm(down), 1e-9)
    if "direction" in args:
        comb = np.tile(np.array(obj.matrix_world.to_3x3().inverted() @ _vector(args["direction"])), (count, 1))
    elif kind == 'SCALP' and marks is not None:  # Away from the crown.
        crown = np.array((0.008, 0.055, 1.735)) * scale
        comb = _unit(root - crown) + np.array((0, 0, -0.25))
        parting = args.get("parting", "NONE")
        if parting != "NONE":
            line = {"LEFT": 0.03, "MIDDLE": 0.0, "RIGHT": -0.03}[parting] * scale
            front = np.clip((0.06 * scale - root[:, 1]) / (0.05 * scale), 0, 1)[:, None]
            aside = np.stack([np.sign(root[:, 0] - line), np.full(count, 0.25), np.full(count, -0.15)], axis=1)
            comb = comb * (1 - front) + aside * front
    elif kind == 'EYEBROWS':
        along = np.clip((np.abs(root[:, 0]) / scale - 0.0095) / 0.041, 0, 1)
        comb = np.stack([np.sign(root[:, 0]), np.zeros(count), 1.1 * (1 - along) ** 2 - 0.25 * along], axis=1)
    elif coat:
        comb = _unit((coat[forms.FLOW][chosen] * share).sum(axis=1)) + down * 0.12 + askew
    else:
        comb = np.tile(down, (count, 1))
    comb = comb + random.normal(0, 0.12, (count, 3))
    flat = _unit(comb - normal * (comb * normal).sum(axis=1, keepdims=True))
    way = _unit(normal * (1 - lie) + flat * lie)
    long = (length * (1 - spread * random.random(count)))[:, None, None]
    lie = lie if np.ndim(lie) == 0 else lie[:, :, None]
    # Rises from the skin, turns over to where it is combed, and hangs by its own weight.
    hang = np.clip(length * size / 0.12, 0, 1) * (0 if kind in {'GRASS', 'STUBBLE'} else 1)
    hang = hang if np.ndim(hang) == 0 else hang[:, None, None]
    strands = root[:, None] + (way[:, None] * t + flat[:, None] * 0.35 * lie * t ** 2 + down * hang * 0.8 * t ** 2) * long
    if falls:
        strands = _fallen(obj, root, normal, comb, length, long, steps, scale, args.get("parting", "MIDDLE"), random)
    if clump > 0 and count > 20:
        if not coat:
            leaders = random.choice(count, max(1, count // 60), replace=False)
            nearest = _in_locks(root, leaders, 0.004 * scale if marks is not None else float(np.median(length)) * 0.1)
        lead = strands[leaders[nearest]]
        if coat:  # Short hair does not reach over to a tuft that is far away.
            near = np.clip(1.2 - np.linalg.norm(lead[:, 0] - root, axis=1) / (0.5 * length), 0, 1)[:, None, None]
            clump = clump * near
        strands = strands + (lead - strands) * (clump * t ** 1.5)
    if curl > 0:
        turns = args.get("curls", 1.0 + 3 * curl)
        phase = random.random(count)[:, None, None] * 2 * np.pi
        across, third = flat, np.cross(flat, normal)
        ring = curl * 0.12 * long * t
        strands = strands + (np.sin(phase + t * turns * 2 * np.pi) * third[:, None] +
                             (np.cos(phase + t * turns * 2 * np.pi) - np.cos(phase)) * np.cross(third, across)[:, None]) * ring
    frizz = args.get("frizz", 0.1)
    if frizz > 0:
        wild = np.cumsum(random.normal(0, 1, strands.shape), axis=1) / np.sqrt(steps)
        strands = strands + wild * t * long * 0.12 * frizz
    if coat:
        strands = _on_body(corners, _as_long(strands, long), length > max(4 * usual, 0.05 / size), long)
    if marks is not None and kind in {'SCALP', 'BEARD', 'EYEBROWS'}:
        strands = _outside(_as_long(strands, long), scale)
    return _as_long(strands, long)


def _fallen(obj, root, normal, comb, length, long, steps, scale, parting, random):
    """
    Long hair: it lies on the head, goes round the face and hangs from there, over neck and shoulders. That is found for
    some hundred guides that feel the skin at every step; the strands between them do as their neighbours do.
    """
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    corners, _normals, _areas = _surface(obj)
    near = corners[(corners[:, 0, 2] > 1.05 * scale) & (np.abs(corners[:, 0, 0]) < 0.3 * scale)]
    tree = BVHTree.FromPolygons(near.reshape(-1, 3).tolist(), np.arange(len(near) * 3).reshape(-1, 3).tolist())
    line = {"LEFT": 0.03, "MIDDLE": 0.0, "RIGHT": -0.03}.get(parting, 0.0) * scale
    side = np.where(root[:, 0] >= line, 1.0, -1.0)
    chosen = random.choice(len(root), min(1100, len(root)), replace=False)
    p, sign = root[chosen] / scale, side[chosen]
    out, way = normal[chosen], _unit(comb[chosen])
    # Away from the parting in front, from the crown to all sides behind.
    front = np.clip((0.035 - p[:, 1]) / 0.06, 0, 1)[:, None]
    aside = np.stack([sign, np.full(len(p), 0.55), np.full(len(p), 0.1)], axis=1)
    way = _unit(way * (1 - front) + aside * front)
    over = 0.0022 + 0.011 * np.clip((p[:, 2] - 1.6) / 0.14, 0, 1) * random.uniform(0.5, 1.2, len(p))  # The hair of the crown lies over the rest.
    step, guides, now = length / scale / (steps - 1), [p], _unit(out * 0.5 + way)
    for i in range(1, steps):
        s = i * step
        ahead = np.clip((-0.028 - p[:, 1]) / 0.03, 0, 1) * np.clip((0.088 - np.abs(p[:, 0])) / 0.02, 0, 1) * (p[:, 2] > 1.5)  # Before the face.
        round_ = np.stack([sign * 1.0, np.full(len(p), 0.9), np.full(len(p), 0.0)], axis=1) * ahead[:, None] * 2.2
        now = _unit(now * 0.8 + way * 0.5 * np.exp(-s / 0.06) + np.array((0, 0, -1.0)) * (0.15 + 0.75 * min(s / 0.1, 1)) + round_)
        goal = p + now * step
        for k, place in enumerate(goal):
            found, facing, _index, _far = tree.find_nearest(place * scale)
            if found is None:
                continue
            found, facing = np.array(found) / scale, np.array(facing)
            high = float((place - found) @ facing)
            if high < over[k]:
                goal[k] = place + facing * (over[k] - high)
        now = _unit(goal - p)
        p = p + now * step
        guides.append(p)
    guides = np.stack(guides, axis=1)
    offsets = (guides - guides[:, :1]) * scale
    strands = np.zeros((len(root), steps, 3))
    for which in (1.0, -1.0):
        mine, led = np.flatnonzero(side == which), np.flatnonzero(sign == which)
        if not len(mine) or not len(led):
            continue
        known = KDTree(len(led))
        for i in led:
            known.insert(guides[i, 0] * scale, int(i))
        known.balance()
        found = [known.find_n(place, 3) for place in root[mine]]
        index = np.array([[hit[1] for hit in (hits * 3)[:3]] for hits in found])
        share = 1 / (np.array([[hit[2] for hit in (hits * 3)[:3]] for hits in found]) + 0.002 * scale) ** 2
        share /= share.sum(axis=1, keepdims=True)
        strands[mine] = (offsets[index] * share[:, :, None, None]).sum(axis=1)
    # Not all lie equally close, and not all are equally long.
    t = np.linspace(0, 1, steps)[None, :, None]
    loose = _unit(normal + random.normal(0, 0.5, normal.shape))[:, None] * (0.007 * scale * np.abs(random.normal(0, 1, len(root))))[:, None, None]
    strands = strands * (long / length) + loose * np.minimum(t * 5, 1)
    return root[:, None] + strands


def _as_long(strands, long):
    """Bends and curls take up length: make every strand as long as it was meant to be, measured along it."""
    now = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1)[:, None, None]
    return strands[:, :1] + (strands - strands[:, :1]) * (long / np.maximum(now, 1e-9))


def _on_body(corners, strands, which, long):
    """Long hair, such as a mane, falls over the body and not through it."""
    which = np.flatnonzero(which)
    if not len(which):
        return strands
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons(corners.reshape(-1, 3).tolist(), np.arange(len(corners) * 3).reshape(-1, 3).tolist())
    strands = strands.copy()
    rng = np.random.default_rng(3)
    over = rng.uniform(0.004, 0.03, len(which)) * long[which, 0, 0]
    some = strands[which]
    for i in range(1, some.shape[1]):
        here = some[:, i]
        for k, place in enumerate(here):
            found, facing, _index, _far = tree.find_nearest(place, float(long[which[k], 0, 0]))
            if found is None:
                continue
            high = (place[0] - found[0]) * facing[0] + (place[1] - found[1]) * facing[1] + (place[2] - found[2]) * facing[2]
            if high < over[k]:
                shift = np.array(facing) * (over[k] - high)
                some[k, i:] += shift * np.linspace(1, 0.6, some.shape[1] - i)[:, None]
    strands[which] = some
    return strands


def _outside(strands, scale):
    """Keep hair out of the head: what would run through the skull lies on it instead."""
    centre, radii = np.array((0, 0.014, 1.656)) * scale, np.array((0.0765, 0.0955, 0.0935)) * scale
    away = (strands - centre) / radii
    far = np.linalg.norm(away, axis=2, keepdims=True)
    inside = (far < 1) & (strands[:, :, 2:3] > 1.6 * scale)
    inside[:, 0] = False
    return np.where(inside, centre + away / np.maximum(far, 1e-6) * radii, strands)


def _covering(body, strands):
    """How thick strands have to be for a coat that lets little skin through, however many there are. Real fur is finer and has a hundred times as many."""
    areas = _surface(body)[2]
    lengths = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum()
    return float(np.clip(1.5 * areas.sum() / max(lengths, 1e-9), 0.00006, 0.0012)) * body.matrix_world.median_scale


def _hair_material(name, color, kind, attribute=""):
    material = bpy.data.materials.new(name)
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    info, ramp = tree.nodes.new("ShaderNodeHairInfo"), tree.nodes.new("ShaderNodeValToRGB")
    # No two strands have quite the same colour.
    for element, by in zip(ramp.color_ramp.elements, (0.62, 1.45)):
        element.color = (*[min(v * by, 1.0) for v in color[:3]], 1.0)
    tree.links.new(info.outputs["Random"], ramp.inputs["Fac"])
    if attribute:  # Every strand has the colour of the place it grows on.
        for element, by in zip(ramp.color_ramp.elements, (0.55, 1.5)):
            element.color = (by, by, by, 1.0)
        own, mix = tree.nodes.new("ShaderNodeAttribute"), tree.nodes.new("ShaderNodeMix")
        own.attribute_name, mix.data_type, mix.blend_type = attribute, 'RGBA', 'MULTIPLY'
        mix.inputs[0].default_value = 1.0
        tree.links.new(own.outputs["Color"], mix.inputs[6])
        tree.links.new(ramp.outputs["Color"], mix.inputs[7])
        tree.links.new(mix.outputs[2], shader.inputs["Base Color"])
    else:
        tree.links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.6 if kind == 'GRASS' else 0.52 if attribute else 0.42
    if attribute:
        shader.inputs["Specular IOR Level"].default_value = 0.3
    shader.inputs["Anisotropic"].default_value = 0.6
    shader.inputs["Specular IOR Level"].default_value = 0.35
    if kind != 'GRASS' and not attribute:
        # In the finished picture light goes through hair and shines twice, once white and once in its colour. The quick view cannot do that.
        seen = next(node for node in tree.nodes if node.type == 'OUTPUT_MATERIAL')
        seen.target = 'EEVEE'
        real, end = tree.nodes.new("ShaderNodeBsdfHairPrincipled"), tree.nodes.new("ShaderNodeOutputMaterial")
        real.parametrization, end.target = 'COLOR', 'CYCLES'
        for name, value in (("Roughness", 0.32), ("Radial Roughness", 0.38), ("Coat", 0.0), ("Random Roughness", 0.2), ("IOR", 1.45)):
            if name in real.inputs:
                real.inputs[name].default_value = value
        deeper = tree.nodes.new("ShaderNodeHueSaturation")  # Light that wanders through many strands makes them paler than their colour.
        deeper.inputs["Saturation"].default_value, deeper.inputs["Value"].default_value = 0.9, 0.68
        tree.links.new(ramp.outputs["Color"], deeper.inputs["Color"])
        tree.links.new(deeper.outputs[0], real.inputs["Color"])
        tree.links.new(real.outputs[0], end.inputs["Surface"])
    material.diffuse_color = (*color[:3], 1.0)
    return material


def add_hair(args):
    """The tool ``add_hair``."""
    body = find_mesh(args["name"])
    kind = args["kind"]
    name = "{:s} {:s}".format(body.name, kind.lower())
    old = bpy.context.scene.objects.get(name)
    if old is not None and old.type != 'CURVES':
        raise ToolError("there already is an object called {!r}".format(name))
    random = np.random.default_rng(int(args.get("seed", 1)))
    if "around" not in args and "above" not in args:  # It knows its place on the face the figure was made with.
        from . import likeness
        with likeness.as_made(body):
            return _hair_added(args, body, kind, name, old, random)
    return _hair_added(args, body, kind, name, old, random)


def _hair_added(args, body, kind, name, old, random):
    from . import skeleton
    rig = skeleton.mover(body)
    if rig is not None and skeleton.body(rig) != body:
        rig = None
    keep = skeleton._at_rest(rig) if rig is not None else None  # It grows on the body as it stands, and goes along from there.
    try:
        known = {}
        strands = _grown(body, kind, args, random, known).astype(np.float32)
    finally:
        if rig is not None:
            skeleton._put_back(rig, keep)
    count, steps = strands.shape[:2]
    data = bpy.data.hair_curves.new(name)
    data.add_curves([steps] * count)
    data.points.foreach_set("position", strands.ravel())
    usual = _HAIR[kind][2] if "coat" not in known else _covering(body, strands)
    given = args.get("thickness", usual)
    if "coat" in known and given < usual * 0.85:  # Skin that shines through makes an animal of plastic.
        given, note = usual, ", because thinner ones would let the skin through; more strands (count) can be thinner"
    else:
        note = ""
    thick = given / max(body.matrix_world.median_scale, 1e-9) / 2
    taper = np.linspace(1, 0.25 if kind != 'STUBBLE' else 0.8, steps, dtype=np.float32) ** 0.8
    each = random.uniform(0.8, 1.2, count).astype(np.float32) * np.asarray(known.get("fine", 1.0), np.float32)
    radius = data.attributes.new("radius", 'FLOAT', 'POINT')
    radius.data.foreach_set("value", (each[:, None] * taper[None] * thick).ravel())
    color = _color(args["color"]) if "color" in args else (0.045, 0.024, 0.012) if kind != 'GRASS' else (0.08, 0.2, 0.03)
    if old is not None:  # The same kind again takes the place of the old one.
        before = old.data
        bpy.data.objects.remove(old)
        if not before.users:
            bpy.data.hair_curves.remove(before)
    if "coat" in known and "color" not in args:
        color = tuple(float(v) for v in known["coat"][:, :3].mean(axis=0))
        shades = data.attributes.new(COAT, 'FLOAT_COLOR', 'CURVE')
        shades.data.foreach_set("color", known["coat"].astype(np.float32).ravel())
        data.materials.append(_hair_material(name, color, kind, COAT))
    else:
        data.materials.append(_hair_material(name, color, kind))
    hair = bpy.data.objects.new(name, data)
    hair.parent = body
    data.surface = body
    bpy.context.scene.collection.objects.link(hair)
    bpy.context.scene.render.hair_type = 'STRIP'  # As thin as it is. The usual way draws no strand under one pixel, which makes stubble a beard.
    if rig is not None:
        keep = skeleton._at_rest(rig)
        try:
            skeleton._hair(rig, body, hair)
        finally:
            skeleton._put_back(rig, keep)
    bpy.context.view_layer.update()
    lengths = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1) * body.matrix_world.median_scale
    return "{:s} {:s}: {:d} single strands on {:s}, {:.3g} to {:.3g} m long, {:.2g} mm thick at the root. They move with it".format(
        "replaced" if old is not None else "added", one_line(hair.name), count, one_line(body.name), float(lengths.min()), float(lengths.max()),
        given * 1000) + note + (", each part with its own length, colour and direction" if "coat" in known else "")


# -----------------------------------------------------------------------------
# Skin

_LIPS = (0.0255, 0.024, 0.0112)  # Half of their width, depth and height.
MARKS = {
    # kind: usual width in metres, height of the bump, colour it takes on, how much
    'PIMPLE': (0.0032, 0.0007, (0.62, 0.13, 0.1), 0.75),
    'WHITEHEAD': (0.0028, 0.0007, (0.85, 0.68, 0.5), 0.6),
    'MOLE': (0.0035, 0.0005, (0.09, 0.04, 0.025), 0.92),
    'FRECKLE': (0.0022, 0.0, (0.33, 0.15, 0.07), 0.55),
    'SCAR': (0.005, -0.0004, (0.8, 0.5, 0.43), 0.5),
}
MOST_MARKS = 60


def _nodes(tree):
    def new(kind, **values):
        node = tree.nodes.new("ShaderNode" + kind)
        for key, value in values.items():
            if key.startswith("in_"):
                key = key[3:].replace("_", " ")
                node.inputs[int(key) if key.isdigit() else key].default_value = value
            else:
                setattr(node, key, value)
        return node
    return new, tree.links.new


def _spot():
    """A group that says how much a point belongs to a round spot, and how high it rises there."""
    group = bpy.data.node_groups.get("aratasi spot")
    if group is not None:
        return group
    group = bpy.data.node_groups.new("aratasi spot", 'ShaderNodeTree')
    for name, kind in (("Place", 'NodeSocketVector'), ("Centre", 'NodeSocketVector'), ("Radius", 'NodeSocketFloat'),
                       ("Height", 'NodeSocketFloat'), ("Amount", 'NodeSocketFloat'), ("Tint", 'NodeSocketColor'),
                       ("Colour", 'NodeSocketColor'), ("Relief", 'NodeSocketFloat')):
        group.interface.new_socket(name, in_out='INPUT', socket_type=kind)
    group.interface.new_socket("Colour", in_out='OUTPUT', socket_type='NodeSocketColor')
    group.interface.new_socket("Relief", in_out='OUTPUT', socket_type='NodeSocketFloat')
    new, link = _nodes(group)
    into, out = group.nodes.new("NodeGroupInput"), group.nodes.new("NodeGroupOutput")
    away = new("VectorMath", operation='DISTANCE')
    share = new("Math", operation='DIVIDE')
    ragged = new("TexNoise", in_Scale=900.0, in_Detail=2.0)
    uneven = new("Math", operation='MULTIPLY_ADD', in_1=0.35)
    fade = new("MapRange", interpolation_type='SMOOTHERSTEP', in_From_Min=1.2, in_From_Max=0.35, in_To_Min=0.0, in_To_Max=1.0)
    strong = new("Math", operation='MULTIPLY')
    mix = new("Mix", data_type='RGBA')
    rise = new("Math", operation='MULTIPLY_ADD')
    link(into.outputs["Place"], away.inputs[0])
    link(into.outputs["Centre"], away.inputs[1])
    link(away.outputs["Value"], share.inputs[0])
    link(into.outputs["Radius"], share.inputs[1])
    link(into.outputs["Place"], ragged.inputs["Vector"])
    link(ragged.outputs[0], uneven.inputs[0])
    link(share.outputs[0], uneven.inputs[2])
    link(uneven.outputs[0], fade.inputs["Value"])
    link(fade.outputs[0], strong.inputs[0])
    link(into.outputs["Amount"], strong.inputs[1])
    link(strong.outputs[0], mix.inputs[0])
    link(into.outputs["Colour"], mix.inputs[6])
    link(into.outputs["Tint"], mix.inputs[7])
    link(fade.outputs[0], rise.inputs[0])
    link(into.outputs["Height"], rise.inputs[1])
    link(into.outputs["Relief"], rise.inputs[2])
    link(mix.outputs[2], out.inputs["Colour"])
    link(rise.outputs[0], out.inputs["Relief"])
    return group


def _scattered(obj, item, random):
    """Places for ``count`` marks on the surface around a point."""
    corners, _normals, areas = _surface(obj)
    middles = corners.mean(axis=1)
    centre = np.array(obj.matrix_world.inverted() @ _vector(item["at"]))
    radius = item.get("spread", 0.03) / max(obj.matrix_world.median_scale, 1e-9)
    weight = areas * (np.linalg.norm(middles - centre, axis=1) < radius)
    if weight.sum() <= 0:
        raise ToolError("there is no skin within {:g} m of {!s}".format(item.get("spread", 0.03), list(item["at"])))
    return middles[random.choice(len(weight), int(item["count"]), p=weight / weight.sum())]


def _placed(obj, marks, random):
    """Every mark as (kind, place in the object's space, width in metres)."""
    found = []
    to_object = obj.matrix_world.inverted()
    for item in marks:
        usual = MARKS[item["kind"]][0]
        if item.get("count", 1) > 1:
            places = _scattered(obj, item, random)
        else:
            good, near, _normal, _face = obj.closest_point_on_mesh(to_object @ _vector(item["at"]))
            if not good or (obj.matrix_world @ near - _vector(item["at"])).length > 0.03:
                raise ToolError("{!s} is not on the skin of {:s}".format(list(item["at"]), one_line(obj.name)))
            places = [np.array(near)]
        for place in places:
            width = item.get("size", usual) * (random.uniform(0.7, 1.3) if len(places) > 1 else 1.0)
            found.append((item["kind"], [float(v) for v in place], float(width)))
    return found


def go_along(obj, there):
    """The face under a skin was moved: its marks and the colour of its lips go to where ``there`` takes them."""
    from . import likeness
    size = max(obj.matrix_world.median_scale, 1e-9)
    for slot in obj.material_slots:
        if slot.material is None or _SKIN not in slot.material or not slot.material.node_tree:
            continue
        known, nodes = json.loads(slot.material[_SKIN]), slot.material.node_tree.nodes
        if known["marks"]:
            places = there(np.array([at for _kind, at, _width in known["marks"]], float))
            spots = [node for node in nodes if node.type == 'GROUP' and node.name.startswith("Spot")]
            for i, (mark, place) in enumerate(zip(known["marks"], places)):
                mark[1] = [float(v) for v in place]
                if len(spots) == len(places):
                    spots[i].inputs["Centre"].default_value = [float(v) * size for v in place]
            slot.material[_SKIN] = json.dumps(known)
        if "Lips middle" in nodes and "Lips size" in nodes:
            marks, scale = _marks(obj)
            wide, high = likeness.lips(obj)
            nodes["Lips middle"].inputs[1].default_value = [float(v) for v in (marks["mouth"] + np.array((0, 0.004, -0.0003)) * scale) * size]
            nodes["Lips size"].inputs[1].default_value = [float(v) * scale * size for v in (_LIPS[0] * wide, _LIPS[1], _LIPS[2] * high)]


def _lines(obj, known):
    """The folds of a face, as many as its age has or as were asked for. Returns whether there are any."""
    if not {"aratasi_landmarks", "aratasi_scale"} <= set(obj.keys()):
        return False
    if "wrinkles" not in known:
        known["wrinkles"] = round(folds.usual(float(obj.get("aratasi_age", 30))), 2)
    from . import likeness
    shape, points = likeness.shape_of(obj), likeness._read(obj) / float(obj["aratasi_scale"])
    return folds.lay(obj, min(max(known["wrinkles"], 0.0), 1.2), points if shape is None else shape.back(points)) > 1e-5


def add_skin(args):
    """The tool ``add_skin``: give a mesh skin, or change the skin it has."""
    obj = find_mesh(args["name"])
    material = next((slot.material for slot in obj.material_slots if slot.material is not None and _SKIN in slot.material), None)
    known = json.loads(material[_SKIN]) if material is not None else {"marks": []}
    for key in ("color", "pores", "wrinkles", "redness", "oiliness", "lips"):
        if key in args:
            known[key] = list(_color(args[key])) if key == "color" else float(args[key])
    lines = _lines(obj, known)
    random = np.random.default_rng(int(args.get("seed", 1)))
    fresh = _placed(obj, args.get("marks") or (), random)
    known["marks"] = ([] if args.get("clear_marks") else known["marks"]) + fresh
    if len(known["marks"]) > MOST_MARKS:
        raise ToolError("at most {:d} marks; use FRECKLE sparingly or a larger redness instead".format(MOST_MARKS))
    color = known.get("color", [0.58, 0.33, 0.23])
    if material is None:
        material = bpy.data.materials.new(obj.name + " skin")
        if obj.material_slots:
            obj.material_slots[0].material = material
        else:
            obj.data.materials.append(material)
    material[_SKIN] = json.dumps(known)
    material.diffuse_color = (*color[:3], 1.0)
    obj.add_rest_position_attribute = True  # Pores stay where they are when the body bends.
    size = max(obj.matrix_world.median_scale, 1e-9)

    tree = material.node_tree
    tree.nodes.clear()
    new, link = _nodes(tree)
    out, shader = new("OutputMaterial"), new("BsdfPrincipled")
    link(shader.outputs[0], out.inputs["Surface"])
    place = new("Attribute", attribute_name="rest_position")
    metres = new("VectorMath", operation='SCALE')
    metres.inputs["Scale"].default_value = size
    link(place.outputs["Vector"], metres.inputs[0])
    where = metres.outputs[0]

    # Colour: blood under the skin in patches, finer mottling, and the tips that are redder.
    patches, fine = new("TexNoise", in_Scale=28.0, in_Detail=3.0), new("TexNoise", in_Scale=420.0, in_Detail=4.0)
    for noise in (patches, fine):
        link(where, noise.inputs["Vector"])
    red = known.get("redness", 0.35)
    warm = new("Mix", data_type='RGBA')
    warm.inputs[6].default_value = (*color[:3], 1)
    warm.inputs[7].default_value = (min(color[0] * 1.08, 1), color[1] * 0.68, color[2] * 0.66, 1)
    much = new("MapRange", in_From_Min=0.42, in_From_Max=0.75, in_To_Min=0.0, in_To_Max=min(red * 1.2, 1.0))
    link(patches.outputs[0], much.inputs["Value"])
    link(much.outputs[0], warm.inputs[0])
    mottled = new("Mix", data_type='RGBA', blend_type='MULTIPLY')
    shade = new("MapRange", in_From_Min=0.3, in_From_Max=0.7, in_To_Min=0.86, in_To_Max=1.08)
    mottled.inputs[0].default_value = 1.0
    link(fine.outputs[0], shade.inputs["Value"])
    link(warm.outputs[2], mottled.inputs[6])
    link(shade.outputs[0], mottled.inputs[7])
    tint = mottled.outputs[2]

    # Relief in metres: pores about a millimetre apart, and the fine net of lines between them.
    pores, net = new("TexVoronoi", in_Scale=1050.0), new("TexVoronoi", feature='DISTANCE_TO_EDGE', in_Scale=620.0)
    bent = new("VectorMath", operation='MULTIPLY_ADD')
    bent.inputs[1].default_value = (0.0006,) * 3
    link(fine.outputs[1], bent.inputs[0])
    link(where, bent.inputs[2])
    link(bent.outputs[0], pores.inputs["Vector"])
    link(bent.outputs[0], net.inputs["Vector"])
    pit = new("MapRange", in_From_Min=0.0, in_From_Max=0.42, in_To_Min=-0.00009 * known.get("pores", 0.5) * 2, in_To_Max=0.0)
    line = new("MapRange", in_From_Min=0.0, in_From_Max=0.16, in_To_Min=-0.00012 * min(known.get("wrinkles", 0.2), 0.3 + 0.12 * known.get("wrinkles", 0.2)), in_To_Max=0.0)
    link(pores.outputs["Distance"], pit.inputs["Value"])
    link(net.outputs["Distance"], line.inputs["Value"])
    both = new("Math", operation='ADD')
    link(pit.outputs[0], both.inputs[0])
    link(line.outputs[0], both.inputs[1])
    relief = both.outputs[0]
    if lines:
        height, crease = folds.relief(new, link, where)
        deeper = new("Math", operation='ADD')
        link(relief, deeper.inputs[0])
        link(height, deeper.inputs[1])
        relief = deeper.outputs[0]
        # At the bottom of a fold less light arrives and the skin is redder.
        dark, share = new("Mix", data_type='RGBA', blend_type='MULTIPLY'), new("Math", operation='MULTIPLY')
        dark.inputs[7].default_value = (0.72, 0.56, 0.52, 1)
        share.inputs[1].default_value = 0.6
        link(crease, share.inputs[0])
        link(share.outputs[0], dark.inputs[0])
        link(tint, dark.inputs[6])
        tint = dark.outputs[2]
    marks, scale = _marks(obj)
    red_lips = min(known.get("lips", 0.55), 1.0)
    if red_lips > 0 and human.LIPS in obj.data.attributes:
        there, much = new("Attribute", attribute_name=human.LIPS), new("Math", operation='MULTIPLY')
        much.inputs[1].default_value = red_lips
        link(there.outputs["Fac"], much.inputs[0])
        lips = new("Mix", data_type='RGBA')
        lips.inputs[7].default_value = (min(color[0] * 0.92, 1), color[1] * 0.42, color[2] * 0.47, 1)
        link(much.outputs[0], lips.inputs[0])
        link(tint, lips.inputs[6])
        tint = lips.outputs[2]
        # Lips have no pores, but fine furrows from the inside to the outside.
        across, furrows, deep = new("VectorMath", operation='MULTIPLY'), new("TexNoise", in_Detail=2.0, in_Scale=1.0), new("MapRange", in_From_Min=0.3, in_From_Max=0.6, in_To_Min=-0.00016, in_To_Max=0.0)
        across.inputs[1].default_value = (1100.0, 260.0, 130.0)
        link(where, across.inputs[0])
        link(across.outputs[0], furrows.inputs["Vector"])
        link(furrows.outputs[0], deep.inputs["Value"])
        smooth = new("Mix", data_type='FLOAT')
        link(there.outputs["Fac"], smooth.inputs[0])
        link(relief, smooth.inputs[2])
        link(deep.outputs[0], smooth.inputs[3])
        relief = smooth.outputs[0]
    elif red_lips > 0 and marks is not None:
        # A flattened ball round the mouth, whose edge follows the lips.
        middle = marks["mouth"] * size
        moved, shaped, away = new("VectorMath", operation='SUBTRACT'), new("VectorMath", operation='DIVIDE'), new("VectorMath", operation='LENGTH')
        moved.name, shaped.name = "Lips middle", "Lips size"
        from . import likeness
        wide, high = likeness.lips(obj)
        moved.inputs[1].default_value = [float(v) for v in middle + np.array((0, 0.004, -0.0003)) * scale * size]
        shaped.inputs[1].default_value = [float(v) * scale * size for v in (_LIPS[0] * wide, _LIPS[1], _LIPS[2] * high)]
        edge = new("MapRange", interpolation_type='SMOOTHSTEP', in_From_Min=1.04, in_From_Max=0.8, in_To_Min=0.0, in_To_Max=red_lips)
        lips = new("Mix", data_type='RGBA')
        lips.inputs[7].default_value = (min(color[0] * 0.92, 1), color[1] * 0.42, color[2] * 0.47, 1)
        link(where, moved.inputs[0])
        link(moved.outputs[0], shaped.inputs[0])
        link(shaped.outputs[0], away.inputs[0])
        link(away.outputs["Value"], edge.inputs["Value"])
        link(edge.outputs[0], lips.inputs[0])
        link(tint, lips.inputs[6])
        tint = lips.outputs[2]
    for kind, at, width in known["marks"]:
        _usual, high, stain, amount = MARKS[kind]
        spot = new("Group")
        spot.node_tree = _spot()
        spot.label = kind.lower()
        spot.name = "Spot"
        for key, value in (("Centre", [v * size for v in at]), ("Radius", width / 2), ("Height", high * width / _usual), ("Amount", amount),
                           ("Tint", (*stain, 1))):
            spot.inputs[key].default_value = value
        link(where, spot.inputs["Place"])
        link(tint, spot.inputs["Colour"])
        link(relief, spot.inputs["Relief"])
        tint, relief = spot.outputs["Colour"], spot.outputs["Relief"]
    bump = new("Bump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = 1.0  # The relief is in metres already.
    link(relief, bump.inputs["Height"])
    link(bump.outputs[0], shader.inputs["Normal"])
    link(tint, shader.inputs["Base Color"])

    oily = known.get("oiliness", 0.35)
    rough = new("MapRange", in_From_Min=0.3, in_From_Max=0.7, in_To_Min=max(0.62 - 0.42 * oily, 0.05), in_To_Max=0.7 - 0.3 * oily)
    link(patches.outputs[0], rough.inputs["Value"])
    link(rough.outputs[0], shader.inputs["Roughness"])
    shader.inputs["Subsurface Weight"].default_value = 0.18
    shader.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
    shader.inputs["Subsurface Scale"].default_value = 0.004
    shader.inputs["Specular IOR Level"].default_value = 0.45
    if "aratasi_wet" in obj:
        from . import wet
        wet.again(obj)
    text = "{:s} has skin: pores about 1 mm apart, fine lines, redness in patches".format(one_line(obj.name))
    if lines:
        text += ", and the folds of a face at wrinkles {:.2g}".format(known["wrinkles"])
        if "wrinkles" not in args and "aratasi_age" in obj:
            text += ", as at the age of {:d}".format(int(obj["aratasi_age"]))
    if known["marks"]:
        text += ", and {:d} marks".format(len(known["marks"]))
    for kind, at, width in fresh[:12]:
        world = obj.matrix_world @ _vector(at)
        text += "\n- {:s} {:.2g} mm across at {!s}".format(kind.lower(), width * 1000, [round(v, 4) for v in world])
    return text
