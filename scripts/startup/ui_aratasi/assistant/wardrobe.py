# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Clothes for figures.

A figure from add_person is never without them. It is made dressed, and whatever takes the clothes away, by a tool, a command or a
script, they are on again before the model sees the scene (see :func:`keep_dressed`). That does not depend on what any model decides.

A garment is cut out of the figure's own skin, stood off from it and smoothed, so that it fits every build, age and height. It is a
child of the figure, and bends with it once there is a skeleton.
"""

import functools

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from . import human, skeleton
from .base import ToolError, find, one_line

TAG = "aratasi_garment"  # On a garment: which item it is.
_FACES = "aratasi_garment_faces"  # How many faces it was made with.
_KIND = "aratasi_kind"  # On a figure from add_person.

# Item: what it covers, its word, how far it stands off the skin in metres at a height of 1.7 m, and its colour.
ITEMS = {
    'T_SHIRT': (("top",), "T-shirt", 0.009, (0.16, 0.27, 0.36)),
    'LONG_SLEEVES': (("top",), "long-sleeved top", 0.010, (0.13, 0.22, 0.20)),
    'TROUSERS': (("bottom",), "trousers", 0.007, (0.035, 0.045, 0.075)),
    'SHORTS': (("bottom",), "shorts", 0.007, (0.10, 0.09, 0.07)),
    'JACKET': (("top",), "jacket", 0.021, (0.055, 0.05, 0.048)),
    'SKIRT': (("bottom",), "skirt", 0.010, (0.09, 0.07, 0.11)),
    'DRESS': (("top", "bottom"), "dress", 0.009, (0.22, 0.05, 0.07)),
    'SHOES': (("feet",), "shoes", 0.007, (0.028, 0.02, 0.016)),
}
_AROUND = 48  # Points round a skirt or a shoe.
USUAL = ('T_SHIRT', 'TROUSERS')
_FILL = {"top": 'T_SHIRT', "bottom": 'TROUSERS'}


def is_figure(obj):
    return obj.type == 'MESH' and _KIND in obj and skeleton.LANDMARKS in obj


# -----------------------------------------------------------------------------
# Which part of the body each point of a skin is

@functools.lru_cache(maxsize=1)
def _net_parts():
    """For each point of the finer net, in its order: how much it is arm, upper arm and head; and where the usual one has it."""
    kept, weights = human.pack(), human.weights()
    sides = (".L", ".R")
    arm = sum(weights[bone + side] for bone in ("upper arm", "forearm", "hand", "fingers") for side in sides)
    upper = sum(weights["upper arm" + side] for side in sides)
    usual = sum(human._usual(False)[:2])[:kept.skin]
    coarse = bpy.data.meshes.new("aratasi wardrobe")
    coarse.from_pydata(usual.tolist(), [], kept.faces)
    names = ("arm", "upper", "head")
    for name, values in zip(names, (arm, upper, weights["head"] + weights["neck"])):
        coarse.attributes.new(name, 'FLOAT', 'POINT').data.foreach_set("value", np.asarray(values, np.float32).ravel())
    obj = bpy.data.objects.new("aratasi wardrobe", coarse)
    bpy.context.scene.collection.objects.link(obj)
    try:
        finer = obj.modifiers.new("Finer", 'SUBSURF')
        finer.levels = finer.render_levels = 2
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
        found = {}
        for name in names:
            values = np.empty(len(mesh.vertices), np.float32)
            mesh.attributes[name].data.foreach_get("value", values)
            found[name] = values
        where = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", where)
        found["where"] = where.reshape(-1, 3).astype(float)
        bpy.data.meshes.remove(mesh)
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(coarse)
    return found


def _parts(figure, points):
    """The same for the points of one figure, also when its skin has since been built anew."""
    net = _net_parts()
    if figure.get(human.NET) == len(points) == len(net["arm"]):
        return net["arm"], net["upper"], net["head"]
    where = net["where"]
    scale = (points[:, 2].max() - points[:, 2].min()) / (where[:, 2].max() - where[:, 2].min())
    tree = KDTree(len(where))
    for i, place in enumerate((where - (0, 0, where[:, 2].min())) * scale):
        tree.insert(place, i)
    tree.balance()
    low = points[:, 2].min()
    near = np.fromiter((tree.find(point - (0, 0, low))[1] for point in points), int, len(points))
    return net["arm"][near], net["upper"][near], net["head"][near]


# -----------------------------------------------------------------------------
# Cutting a garment

def _skin(figure):
    mesh = figure.data
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    return points.reshape(-1, 3).astype(float)


def _wanted(item, figure, points):
    """Which points the garment is cut around, where its hems are, and where its sleeves end."""
    marks = {key: np.array(value) for key, value in figure[skeleton.LANDMARKS].items()}
    height = marks["top of the head"][2]
    z, x = points[:, 2], np.abs(points[:, 0])
    arm, upper, head = _parts(figure, points)
    waist, slack = marks["navel"][2], 0.03 * height
    sleeve = None
    if item in {'T_SHIRT', 'LONG_SLEEVES', 'JACKET', 'DRESS'}:
        low, high = waist - {'JACKET': 0.052, 'DRESS': 0.015}.get(item, 0.085) * height, (0.858 if item == 'JACKET' else 0.838) * height
        short = item in {'T_SHIRT', 'DRESS'}
        shoulder, end = marks["shoulder"], marks["elbow" if short else "wrist"]
        share = 0.62 if item == 'T_SHIRT' else 0.4 if item == 'DRESS' else 0.96
        along = end - shoulder
        length = np.linalg.norm(along)
        along /= length
        sided = np.column_stack((x, points[:, 1], z))
        on_arm = arm > 0.5
        # A jacket closes higher round the neck.
        torso = (~on_arm) & (head < (0.8 if item == 'JACKET' else 0.5)) & (z > low - slack) & (z < high + slack)
        sleeves = on_arm & ((sided - shoulder) @ along < share * length + slack)
        if short:
            sleeves &= upper > 0.35
        sleeve = (shoulder + along * share * length, along)
        return torso | sleeves, low, high, sleeve
    ankle, knee = marks["ankle"][2], marks["knee"][2]
    low, high = (ankle + 0.005 * height if item == 'TROUSERS' else knee + 0.045 * height), waist
    return (arm < 0.25) & (z > low - slack) & (z < high + slack), low, high, sleeve


def _hull(points):
    """The outline round some places of a plane, counterclockwise."""
    ordered = sorted(set(map(tuple, np.round(points, 5).tolist())))
    if len(ordered) < 3:
        return ordered

    def half(places):
        kept = []
        for p in places:
            while len(kept) >= 2 and (kept[-1][0] - kept[-2][0]) * (p[1] - kept[-2][1]) - (kept[-1][1] - kept[-2][1]) * (p[0] - kept[-2][0]) <= 0:
                kept.pop()
            kept.append(p)
        return kept[:-1]
    return half(ordered) + half(ordered[::-1])


def _reach(outline, middle):
    """How far the outline is from ``middle`` in each of the directions round it."""
    angles = np.linspace(0, 2 * np.pi, _AROUND, endpoint=False)
    ways = np.column_stack((np.cos(angles), np.sin(angles)))
    found = np.zeros(_AROUND)
    ring = np.array(outline) - middle
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        along = b - a
        across = ways[:, 0] * along[1] - ways[:, 1] * along[0]
        with np.errstate(divide='ignore', invalid='ignore'):
            far = (a[0] * along[1] - a[1] * along[0]) / across
            share = (a[0] * ways[:, 1] - a[1] * ways[:, 0]) / across
        met = (np.abs(across) > 1e-12) & (far > 0) & (share >= -1e-6) & (share <= 1 + 1e-6)
        found[met] = np.maximum(found[met], far[met])
    return found, ways


def _rings(rings, closed=False):
    """A skin over rings of points, each after the other; ``closed`` shuts both ends."""
    vertices = [tuple(p) for ring in rings for p in ring]
    faces = []
    for i in range(len(rings) - 1):
        a, b = i * _AROUND, (i + 1) * _AROUND
        faces += [(a + j, a + (j + 1) % _AROUND, b + (j + 1) % _AROUND, b + j) for j in range(_AROUND)]
    if closed:
        faces.append(tuple(range(_AROUND))[::-1])
        faces.append(tuple(range((len(rings) - 1) * _AROUND, len(rings) * _AROUND)))
    return vertices, faces


def _skirt(figure, points, stand):
    """One tube from the waist to above the knees, round both legs, which hangs and does not go in again."""
    marks = {key: np.array(value) for key, value in figure[skeleton.LANDMARKS].items()}
    height = marks["top of the head"][2]
    arm = _parts(figure, points)[0]
    high, low = marks["navel"][2] + 0.005 * height, marks["knee"][2] + 0.035 * height
    body = points[(arm < 0.25) & (points[:, 2] > low - 0.03 * height) & (points[:, 2] < high + 0.03 * height)]
    hips = body[np.abs(body[:, 2] - (high + low) / 2) < 0.12 * height]
    middle = np.array((0.0, (hips[:, 1].min() + hips[:, 1].max()) / 2))
    rings, before = [], None
    for step in range(25):
        share = step / 24
        z = high + (low - high) * share
        band = body[np.abs(body[:, 2] - z) < 0.016 * height * min(0.35 + share * 3, 1.0)]  # Close at the waist.
        if len(band) < 12:
            continue
        reach, ways = _reach(_hull(band[:, :2]), middle)
        reach += stand * min(0.65 + share * 3, 1.0) + 0.022 * height * share ** 1.5
        if before is not None:
            reach = np.maximum(reach, before)  # Cloth hangs: it does not follow the body in below the hips.
        before = reach
        rings.append([(middle[0] + ways[j, 0] * reach[j], middle[1] + ways[j, 1] * reach[j], z) for j in range(_AROUND)])
    return _rings(rings)


def _shoes(figure, points, stand):
    """A closed shoe round each foot, without the toes showing through."""
    marks = {key: np.array(value) for key, value in figure[skeleton.LANDMARKS].items()}
    height = marks["top of the head"][2]
    floor, top = points[:, 2].min(), marks["ankle"][2] + 0.004 * height
    vertices, faces = [], []
    angles = np.linspace(0, 2 * np.pi, _AROUND, endpoint=False)
    ways = np.column_stack((np.cos(angles), np.sin(angles)))
    for side in (1.0, -1.0):
        foot = points[(points[:, 2] < top) & (points[:, 0] * side > 0)]
        if len(foot) < 40:
            continue
        back, front = foot[:, 1].max(), foot[:, 1].min()
        slices = []
        for step in range(25):
            share = step / 24
            y = back + (front - back) * share
            band = foot[np.abs(foot[:, 1] - y) < 0.009 * height]
            if len(band) < 8:
                continue
            flat = band[:, (0, 2)]
            middle = (flat.min(axis=0) + flat.max(axis=0)) / 2
            slices.append((step, y, middle, _reach(_hull(flat), middle)[0]))
        if len(slices) < 4:
            continue
        # Evened out from slice to slice, so that no toe shows, and never much inside what it covers.
        reaches = np.array([reach for _step, _y, _middle, reach in slices])
        middles = np.array([middle for _step, _y, middle, _reach_ in slices])
        smooth, centred = reaches.copy(), middles.copy()
        for _ in range(4):
            padded = np.vstack((smooth[:1], smooth, smooth[-1:]))
            smooth = np.maximum((padded[:-2] + 2 * padded[1:-1] + padded[2:]) / 4, reaches * 0.97)
            smooth = (2 * smooth + np.roll(smooth, 1, axis=1) + np.roll(smooth, -1, axis=1)) / 4
            padded = np.vstack((centred[:1], centred, centred[-1:]))
            centred = (padded[:-2] + 2 * padded[1:-1] + padded[2:]) / 4
        rings = []
        for (step, y, _middle, _reach_), middle, reach in zip(slices, centred, smooth):
            # Round at the heel and the toe.
            end = min(step, 24 - step)
            reach = (reach + stand) * (1.0 if end >= 2 else 0.62 + 0.19 * end)
            y_out = y + (stand if step == 0 else -stand * 1.6 if step == 24 else 0.0)
            rings.append([(middle[0] + ways[j, 0] * reach[j], y_out, max(middle[1] + ways[j, 1] * reach[j], floor)) for j in range(_AROUND)])
        more, shut = _rings(rings, closed=True)
        faces += [tuple(i + len(vertices) for i in face) for face in shut]
        vertices += more
    return vertices, faces


def _shaped(figure, vertices, faces):
    """A mesh of these, every face outwards."""
    piece = bpy.data.meshes.new("aratasi garment")
    piece.from_pydata(vertices, [], faces)
    form = bmesh.new()
    form.from_mesh(piece)
    bmesh.ops.recalc_face_normals(form, faces=form.faces)
    form.to_mesh(piece)
    form.free()
    piece.shade_smooth()
    return piece


def _cut(figure, item):
    """The garment as a mesh, in the figure's own directions."""
    points = _skin(figure)
    height = figure[skeleton.LANDMARKS]["top of the head"][2]
    stand = ITEMS[item][2] * height / 1.7
    if item == 'SKIRT':
        return _shaped(figure, *_skirt(figure, points, stand))
    if item == 'SHOES':
        return _shaped(figure, *_shoes(figure, points, stand))
    wanted, low, high, sleeve = _wanted(item, figure, points)
    mesh = figure.data
    body = BVHTree.FromPolygons([tuple(p) for p in points], [tuple(p.vertices) for p in mesh.polygons])
    faces = [face for face in mesh.polygons if all(wanted[i] for i in face.vertices)]
    if not faces:
        raise ToolError("{:s} has no skin where that would be worn".format(one_line(figure.name)))
    order = {}
    cut_faces = [[order.setdefault(i, len(order)) for i in face.vertices] for face in faces]
    piece = bpy.data.meshes.new("aratasi garment")
    piece.from_pydata([tuple(points[i]) for i in order], [], cut_faces)
    # Fewer faces than the skin: cloth has no pores.
    if len(cut_faces) > 9000:
        obj = bpy.data.objects.new("aratasi garment", piece)
        bpy.context.scene.collection.objects.link(obj)
        try:
            fewer = obj.modifiers.new("Fewer", 'DECIMATE')
            fewer.ratio = 9000 / len(cut_faces)
            depsgraph = bpy.context.evaluated_depsgraph_get()
            thinned = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
        finally:
            bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(piece)
        piece = thinned
    form = bmesh.new()
    form.from_mesh(piece)

    def halve(geometry, place, normal):
        """Take away what lies beyond the plane, of the faces given."""
        bmesh.ops.bisect_plane(form, geom=geometry, dist=1e-5, plane_co=place, plane_no=normal, clear_outer=True, clear_inner=False)

    def all_of():
        return [*form.verts, *form.edges, *form.faces]

    def of(faces):
        return list({v for f in faces for v in f.verts}) + list({e for f in faces for e in f.edges}) + faces

    def trunk(face):
        """Not of an arm: arms hang lower than the waist, and are cut where their sleeve ends."""
        if sleeve is None:
            return True
        place, along = Vector(sleeve[0]), Vector(sleeve[1])
        c = face.calc_center_median()
        off = Vector((abs(c.x), c.y, c.z)) - place
        return not ((off - along * off.dot(along)).length < 0.055 * height and off.dot(along) > -0.2 * height)

    halve(all_of(), (0, 0, high), (0, 0, 1))
    halve(of([f for f in form.faces if trunk(f)]), (0, 0, low), (0, 0, -1))
    if sleeve is not None:
        place, along = sleeve
        for side in (1.0, -1.0):
            # Only what is on that arm: the plane would else cut through the body further down.
            some = [f for f in form.faces if f.calc_center_median().x * side > place[0] * 0.8 and
                    (Vector((abs(f.calc_center_median().x), f.calc_center_median().y, f.calc_center_median().z)) - Vector(place)).length < 0.22 * height]
            if some:
                halve(of(some), (place[0] * side, place[1], place[2]), (along[0] * side, along[1], along[2]))
    form.normal_update()
    for vert in form.verts:
        vert.co += vert.normal * stand
    inner = [v for v in form.verts if not v.is_boundary and v.link_edges]
    for _ in range(5):
        moved = [sum((e.other_vert(v).co for e in v.link_edges), Vector()) / len(v.link_edges) for v in inner]
        for vert, place in zip(inner, moved):
            vert.co = vert.co.lerp(place, 0.6)
    # Never inside the skin.
    for vert in form.verts:
        near, normal, _index, _far = body.find_nearest(vert.co)
        if near is not None and (vert.co - near).dot(normal) < stand * 0.8:
            vert.co = near + normal * stand
    form.to_mesh(piece)
    form.free()
    piece.shade_smooth()
    if item != 'DRESS':
        return piece
    # The top of it and the skirt, as one thing.
    vertices = [tuple(v.co) for v in piece.vertices]
    faces = [tuple(p.vertices) for p in piece.polygons]
    below, more = _skirt(figure, points, stand * 1.15)
    faces += [tuple(i + len(vertices) for i in face) for face in more]
    bpy.data.meshes.remove(piece)
    return _shaped(figure, vertices + below, faces)


def _cloth(figure, item, color):
    name = "{:s} {:s} cloth".format(figure.name, ITEMS[item][1])
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    shader = next(node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    color = (*(color if color is not None else ITEMS[item][3]), 1.0)
    shader.inputs["Base Color"].default_value = color
    rough = 0.42 if item == 'SHOES' else 0.85
    shader.inputs["Roughness"].default_value = rough
    material.diffuse_color = color
    material.roughness = rough
    return material


def garments(figure):
    """What the figure wears that counts: there, seen in the picture, and whole."""
    rig = skeleton.mover(figure)
    found = []
    for obj in {*figure.children, *(rig.children if rig is not None and rig != figure else ())}:
        if TAG not in obj or obj.type != 'MESH' or obj.hide_render or obj.hide_viewport:
            continue
        if len(obj.data.polygons) < 0.8 * obj.get(_FACES, 1) or min(abs(s) for s in obj.scale) < 0.9:
            continue
        found.append(obj)
    return found


def _take_off(obj):
    mesh = obj.data
    materials = [m for m in mesh.materials if m is not None]
    bpy.data.objects.remove(obj)
    if not mesh.users:
        bpy.data.meshes.remove(mesh)
    for material in materials:
        if not material.users:
            bpy.data.materials.remove(material)


def wearer(obj):
    """Who wears it, for a garment, so that a person is named and not their shirt; otherwise the thing itself."""
    parent = obj.parent
    if TAG not in obj or parent is None:
        return obj
    return (skeleton.body(parent) or parent) if parent.type == 'ARMATURE' else parent


def put_on(figure, item, color=None):
    """One garment on the figure, in place of what covers the same. Returns the object."""
    rig = skeleton.mover(figure)
    covers = set(ITEMS[item][0])
    for obj in list({*figure.children, *(rig.children if rig is not None and rig != figure else ())}):
        if TAG in obj and covers & set(ITEMS[obj[TAG]][0]):
            _take_off(obj)
    mesh = _cut(figure, item)
    mesh.name = "{:s} {:s}".format(figure.name, ITEMS[item][1])
    mesh.materials.clear()
    mesh.materials.append(_cloth(figure, item, color))
    obj = bpy.data.objects.new(mesh.name, mesh)
    obj[TAG] = item
    obj[_FACES] = len(mesh.polygons)
    if item in {'SKIRT', 'DRESS'}:
        obj[skeleton.HANGS] = True
    (figure.users_collection[0] if figure.users_collection else bpy.context.scene.collection).objects.link(obj)
    obj.parent = figure
    bpy.context.view_layer.update()
    if rig is not None and rig != figure and rig.type == 'ARMATURE':
        skeleton.wear(rig, [obj])
    return obj


def refit(figure):
    """Cut what the figure wears anew, after its body changed its shape, in the same cloth."""
    for obj in list(garments(figure)):
        item, cloth = obj[TAG], obj.data.materials[0] if obj.data.materials else None
        if cloth is None:
            put_on(figure, item)
            continue
        kept, cloth.use_fake_user = cloth.use_fake_user, True  # Or it is thrown away with the garment it was on.
        fresh = put_on(figure, item)
        made = fresh.data.materials[0]
        fresh.data.materials[0] = cloth
        cloth.use_fake_user = kept
        if not made.users:
            bpy.data.materials.remove(made)


def keep_dressed():
    """
    Put clothes back on whatever figure of the scene is without them. Returns what was done, in words, or "".
    """
    scene = bpy.context.scene
    if scene is None:
        return ""
    said = []
    for figure in [obj for obj in scene.objects if is_figure(obj) and not obj.hide_render]:
        covered = {slot for obj in garments(figure) for slot in ITEMS[obj[TAG]][0]}
        missing = [slot for slot in ("top", "bottom") if slot not in covered]
        for slot in missing:
            put_on(figure, _FILL[slot])
        if missing:
            said.append("{:s} was without clothes, which a figure never is: {:s} {:s} put on. Other clothes are given with dress".format(
                one_line(figure.name), " and ".join(ITEMS[_FILL[slot]][1] for slot in missing),
                "were" if len(missing) > 1 or _FILL[missing[0]] == 'TROUSERS' else "was"))
    return " ".join(said)


def dress(args):
    """The tool ``dress``."""
    from . import details
    figure = find(args["name"])
    if not is_figure(figure):
        raise ToolError("{:s} is not a figure from add_person".format(one_line(figure.name)))
    wear = args.get("wear") or [{"item": item} for item in USUAL]
    chosen = [(entry["item"], details._color(entry["color"]) if entry.get("color") else None) for entry in wear]
    covered = [slot for item, _color in chosen for slot in ITEMS[item][0]]
    if len(covered) != len(set(covered)):
        raise ToolError("two of these are worn in the same place: give one for the top and one for below, or a dress for both")
    made = [put_on(figure, item, None if color is None else color[:3]) for item, color in chosen]
    keep_dressed()
    return "{:s} now wears {:s}. They are plain, close-fitting clothes of their own: {:s}".format(
        one_line(figure.name), " and ".join(ITEMS[obj[TAG]][1] for obj in garments(figure)), ", ".join(one_line(obj.name) for obj in made))
