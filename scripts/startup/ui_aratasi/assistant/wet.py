# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Sweat, tears and a blush.

Sweat comes out as beads, each at its own time, grows, and where a bead gets too heavy it runs: down the skin the way
water would, round the eyes, in jerks, with a wet trace behind it. Every drop is tied to the place of the skin it is on,
so it goes along with the face. Skin that sweats shines more and more.

All of that follows from the time alone, so any frame is right at once and nothing has to be stored.
"""

import functools
import json
import math

import bpy
import numpy as np
from mathutils import Vector

from . import acting, breeze, details, face, skeleton
from .base import ToolError, one_line

DROPS = "Drops"
_KEPT = "aratasi_wet"  # On the skin: what makes it shine or redden, to be put back when its material is made anew.
WHERE = ('FACE', 'NECK', 'CHEST', 'BACK', 'BODY')
_SPEED = 0.021  # Metres a second that a drop runs on skin, on average.
_STEP = 0.0009


def _soft(value, wide):
    return np.clip(value / wide, 0, 1)


def _between(value, low, high, wide):
    return _soft(value - low, wide) * _soft(high - value, wide)


def _wet_places(p, where):
    """How much each place of the skin sweats, from 0 to 1. ``p`` are places for a height of 1.75 m."""
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    parts = []
    if where in {'FACE', 'BODY'}:
        parts += [1.0 * _between(z, 1.67, 1.702, 0.008) * _soft(0.055 - x, 0.01) * (y < -0.04),
                  0.85 * _between(z, 1.63, 1.69, 0.012) * _between(x, 0.052, 0.074, 0.006) * _between(y, -0.066, -0.016, 0.01),
                  0.9 * _between(z, 1.5815, 1.5925, 0.002) * _soft(0.02 - x, 0.005) * (y < -0.075),
                  0.6 * _between(z, 1.602, 1.645, 0.008) * _soft(0.013 - x, 0.005) * (y < -0.085),
                  0.3 * _between(z, 1.585, 1.622, 0.012) * _between(x, 0.022, 0.058, 0.012) * (y < -0.04)]
    if where in {'FACE', 'NECK', 'BODY'}:
        parts.append(0.45 * _between(z, 1.45, 1.53, 0.02) * _soft(0.075 - x, 0.015) * (y < 0.05))
    if where in {'CHEST', 'BODY'}:
        parts.append(0.4 * _between(z, 1.27, 1.43, 0.04) * _soft(0.15 - x, 0.04) * (y < -0.04))
    if where in {'BACK', 'BODY'}:
        parts.append(0.4 * _between(z, 1.1, 1.45, 0.05) * _soft(0.16 - x, 0.05) * (y > 0.04))
    return np.max(parts, axis=0)


def _red_places(p):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    cheek = np.exp(-(((x - 0.04) / 0.021) ** 2 + ((z - 1.603) / 0.019) ** 2)) * (y < -0.02)
    nose = 0.55 * np.exp(-((x / 0.014) ** 2 + ((z - 1.606) / 0.012) ** 2)) * (y < -0.09)
    ear = 0.8 * _soft(x - 0.076, 0.004) * _between(z, 1.59, 1.67, 0.01)
    return np.max([cheek, nose, ear], axis=0)


# -----------------------------------------------------------------------------
# Drops

def _nodes():
    """The nodes that make beads and running drops from lines that lie on the skin at rest."""
    name = "Aratasi drops on skin"
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    w, into, end = breeze._tree(name, (("Skin", 'Object'), ("Material", 'Material')))
    link = w.tree.links.new
    skin = w.node('GeometryNodeObjectInfo', (("Object", into["Skin"]),), transform_space='RELATIVE').outputs["Geometry"]

    def own(word, kind='FLOAT'):
        return w.out('GeometryNodeInputNamedAttribute', (("Name", word),), data_type=kind)
    place, looks, turn, rest = skeleton.on_skin(w, skin)
    off = w.out('FunctionNodeRotateVector', (("Vector", w.vector('SUBTRACT', w.out('GeometryNodeInputPosition'), rest)), ("Rotation", turn)))
    facing = w.tree.nodes.new('GeometryNodeCaptureAttribute')
    facing.domain = 'POINT'
    facing.capture_items.new('VECTOR', "Facing")
    link(into["Geometry"], facing.inputs["Geometry"])
    link(looks, facing.inputs["Facing"])
    lines = w.node('GeometryNodeSetPosition', (("Geometry", facing.outputs["Geometry"]), ("Position", w.vector('ADD', place, off)))).outputs[0]

    time = w.node('GeometryNodeInputSceneTime').outputs["Seconds"]
    age = w.math('SUBTRACT', time, own("born"))
    grown = w.math('POWER', w.ramp(w.math('DIVIDE', age, own("grows")), 0.0, 1.0), 0.6)
    # A drop runs in jerks: it stops, gathers, and goes on.
    stops = own("stops")
    way = w.math('MULTIPLY', w.math('MINIMUM', w.math('MAXIMUM', w.math('DIVIDE', w.math('SUBTRACT', time, own("goes")), own("lasts")), 0.0), 1.0), stops)
    done = w.math('FLOOR', way)
    part = w.ramp(w.math('MULTIPLY', w.math('FRACT', way), 1.5), 0.0, 1.0)
    gone = w.math('MINIMUM', w.math('DIVIDE', w.math('ADD', done, part), stops), 1.0)
    keep = w.tree.nodes.new('GeometryNodeCaptureAttribute')
    keep.domain = 'CURVE'
    for word, field in (("Gone", gone), ("Grown", grown), ("Size", own("size"))):
        keep.capture_items.new('FLOAT', word)
        link(field, keep.inputs[word])
    link(lines, keep.inputs["Geometry"])
    trim = w.node('GeometryNodeTrimCurve', (("Curve", keep.outputs["Geometry"]), ("End", w.math('MAXIMUM', keep.outputs["Gone"], 0.004))))
    last = w.out('GeometryNodeCurveEndpointSelection', (("Start Size", 0), ("End Size", 1)))
    seen = w.out('FunctionNodeCompare', ((0, keep.outputs["Grown"]), (1, 0.03)), data_type='FLOAT', operation='GREATER_THAN')
    last = w.out('FunctionNodeBooleanMath', ((0, last), (1, seen)), operation='AND')
    stand = w.out('FunctionNodeAlignRotationToVector', (("Vector", facing.outputs["Facing"]),), axis='Z')
    stand = w.out('FunctionNodeAlignRotationToVector', (("Rotation", stand), ("Vector", w.out('GeometryNodeInputTangent'))), axis='Y', pivot_axis='Z')
    size = w.math('MULTIPLY', w.math('MULTIPLY', keep.outputs["Size"], keep.outputs["Grown"]), w.math('SUBTRACT', 1.0, w.math('MULTIPLY', keep.outputs["Gone"], 0.3)))
    long_ = w.math('ADD', 1.0, w.math('MULTIPLY', w.ramp(keep.outputs["Gone"], 0.0, 0.05), 0.55))
    shape = w.node('ShaderNodeCombineXYZ', ((0, size), (1, w.math('MULTIPLY', size, long_)), (2, w.math('MULTIPLY', size, 0.66)))).outputs[0]
    ball = w.node('GeometryNodeMeshIcoSphere', (("Radius", 1.0), ("Subdivisions", 3))).outputs["Mesh"]
    drops = w.node('GeometryNodeInstanceOnPoints', (("Points", trim.outputs[0]), ("Selection", last), ("Instance", ball), ("Rotation", stand), ("Scale", shape))).outputs[0]
    # What it leaves behind: a thin wet trace that dries from the beginning on.
    ran = w.out('FunctionNodeCompare', ((0, keep.outputs["Gone"]), (1, 0.01)), data_type='FLOAT', operation='GREATER_THAN')
    traces = w.node('GeometryNodeSeparateGeometry', (("Geometry", trim.outputs[0]), ("Selection", ran)), domain='CURVE').outputs[0]
    fresh = w.math('ADD', 0.1, w.math('MULTIPLY', w.node('GeometryNodeSplineParameter').outputs["Factor"], 0.3))
    round_ = w.node('GeometryNodeCurvePrimitiveCircle', (("Resolution", 8), ("Radius", 1.0)), mode='RADIUS').outputs[0]
    trace = w.node('GeometryNodeCurveToMesh', (("Curve", traces), ("Profile Curve", round_), ("Scale", w.math('MULTIPLY', keep.outputs["Size"], fresh)))).outputs[0]
    both = w.tree.nodes.new('GeometryNodeJoinGeometry')
    link(trace, both.inputs[0])
    link(drops, both.inputs[0])
    smooth = w.node('GeometryNodeSetShadeSmooth', (("Mesh", both.outputs[0]), ("Shade Smooth", True))).outputs[0]
    look = w.node('GeometryNodeSetMaterial', (("Geometry", smooth), ("Material", into["Material"])))
    link(look.outputs[0], end)
    return w.tree


def _water():
    known = bpy.data.materials.get("Drops of water")
    if known is not None:
        return known
    material = bpy.data.materials.new("Drops of water")
    material.use_nodes = True
    material.diffuse_color = (0.8, 0.88, 0.92, 1.0)
    tree = material.node_tree
    shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
    for key, value in (("Base Color", (1, 1, 1, 1)), ("Roughness", 0.0), ("IOR", 1.333), ("Transmission Weight", 1.0)):
        shader.inputs[key].default_value = value
    # Light goes through a drop to the skin below it. Without this the skin there lies in shadow, and water looks like dirt.
    end = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    path, most, either, clear, mix = (tree.nodes.new("ShaderNode" + kind) for kind in ("LightPath", "Math", "Math", "BsdfTransparent", "MixShader"))
    most.operation, either.operation = 'MULTIPLY', 'MAXIMUM'
    most.inputs[1].default_value = 0.72  # A drop still has a faint shadow at its edge; that is how it is seen from afar.
    tree.links.new(path.outputs["Is Shadow Ray"], most.inputs[0])
    tree.links.new(most.outputs[0], either.inputs[0])
    tree.links.new(path.outputs["Is Diffuse Ray"], either.inputs[1])
    tree.links.new(either.outputs[0], mix.inputs[0])
    tree.links.new(shader.outputs[0], mix.inputs[1])
    tree.links.new(clear.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], end.inputs["Surface"])
    material.use_raytrace_refraction = True
    return material


def _run_down(tree, start, down, far, chance, scale):
    """The way of a drop over the skin, for a height of 1.75 m, until it is ``far`` or nothing pulls it on."""
    found = tree.find_nearest(start * scale)
    p, n = Vector(found[0]) / scale, Vector(found[1])
    line, aside, went, heading = [p], 0.0, 0.0, None
    eyes = [Vector((face._EYE.x * sign, face._EYE.y, face._EYE.z)) for sign in (1, -1)]
    while went < far:
        pull = down - n * down.dot(n)
        if pull.length < 0.2:  # On the underside: here it hangs, and drops off one day.
            break
        aside = aside * 0.86 + float(chance.normal(0, 0.16))
        pull = pull.normalized() + n.cross(pull).normalized() * aside
        for eye in eyes:
            off = p - eye
            if off.length < 0.024 and p.z > eye.z - 0.008:
                away = Vector((off.x, 0, max(off.z, 0) * 0.3))
                pull += (away - n * away.dot(n)).normalized() * 2.2 * min((0.024 - off.length) / 0.006, 1)
        # It has some way on it, so that a fold of the lid does not lead it aside.
        heading = pull.normalized() if heading is None else (heading * 0.75 + pull.normalized() * 0.25 + down * 0.12).normalized()
        q = p + heading * _STEP
        found = tree.find_nearest(q * scale)
        q, n = Vector(found[0]) / scale, Vector(found[1])
        if (q - p).length < 0.15 * _STEP:
            break
        went += (q - p).length
        p = q
        line.append(p)
    return line


def _drops_of(figure, name, lines, scale):
    """The lines as an object. ``lines`` are rows of (points, born, grows, goes, lasts, stops, size), times in seconds."""
    old = bpy.data.objects.get(name)
    if old is not None:
        data = old.data
        bpy.data.objects.remove(old)
        if not data.users:
            bpy.data.hair_curves.remove(data)
    data = bpy.data.hair_curves.new(name)
    data.add_curves([len(line[0]) for line in lines])
    data.points.foreach_set("position", np.concatenate([np.array([p[:] for p in line[0]], np.float32) for line in lines]).ravel() * scale)
    for number, word in enumerate(("born", "grows", "goes", "lasts", "stops", "size"), 1):
        data.attributes.new(word, 'FLOAT', 'CURVE').data.foreach_set("value", np.array([line[number] * (scale if word == "size" else 1) for line in lines], np.float32))
    data.surface = figure
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = figure
    data.set_types(type='POLY')
    skeleton.bind(obj, figure, points=True)
    modifier = obj.modifiers.new(DROPS, 'NODES')
    modifier.node_group = _nodes()
    breeze._input(modifier, "Skin")[0].value = figure
    breeze._input(modifier, "Material")[0].value = _water()
    data.materials.append(_water())
    return obj


def _skin_from(figure, scale, low):
    """The skin at rest above a height: a tree of it, and the middles, sides and areas of its faces, for a height of 1.75 m."""
    from mathutils.bvhtree import BVHTree
    skin = face._Skin(figure.data)
    inside = (skin.points[:, 2] > low * scale) & (np.abs(skin.points[:, 0]) < 0.25 * scale)
    faces = np.flatnonzero(inside[skin.corner[skin.start]])
    four = faces[skin.total[faces] == 4]
    corners = skin.corner[skin.start[four][:, None] + np.arange(4)]
    known, where = np.unique(corners, return_inverse=True)
    where = where.reshape(-1, 4)
    points = skin.points[known]
    tree = BVHTree.FromPolygons(points.tolist(), where.tolist())
    a, b, c, d = (points[where[:, i]] / scale for i in range(4))
    normal = np.cross(c - a, d - b)
    area = np.linalg.norm(normal, axis=1) / 2
    return tree, (a + b + c + d) / 4, normal / np.maximum(area[:, None] * 2, 1e-12), area


def _head_down(rig, frame):
    """Which way is down for the head at a frame, in its own directions at rest."""
    if rig is None:
        return Vector((0, 0, -1))
    scene = bpy.context.scene
    keep = scene.frame_current
    scene.frame_set(int(frame))
    bone = rig.pose.bones["head"]
    turned = (rig.matrix_world @ bone.matrix @ rig.data.bones["head"].matrix_local.inverted()).to_quaternion()
    scene.frame_set(keep)
    return turned.inverted() @ Vector((0, 0, -1))


def _parts(figure):
    rig = skeleton.of(figure)
    return rig, float(figure.get("aratasi_scale", 1.0))


def _on_the_face_as_made(tool):
    """Where a face sweats, weeps and reddens is known for the one a figure was made with."""
    @functools.wraps(tool)
    def run(figure, *args, **kwargs):
        from . import likeness
        with likeness.as_made(figure):
            return tool(figure, *args, **kwargs)
    return run


@_on_the_face_as_made
def sweat(figure, first, last, strength, where, seed):
    """Beads of sweat from frame ``first`` to ``last``. ``strength`` 0 to 1. Returns the object and what is on it."""
    scene = bpy.context.scene
    rate = scene.render.fps / scene.render.fps_base
    rig, scale = _parts(figure)
    chance = np.random.default_rng(int(seed))
    body = where in {'CHEST', 'BACK', 'BODY'}
    tree, middle, facing, area = _skin_from(figure, scale, 1.05 if body else 1.42)
    much = _wet_places(middle, where) * area
    if much.sum() <= 0:
        raise ToolError("there is no skin there to sweat")
    count = int(round((60 + 420 * strength) * (3.5 if where == 'BODY' else 1.6 if body else 1)))
    chosen = chance.choice(len(much), count, p=much / much.sum())
    start, whole = first / rate, max((last - first) / rate, 0.5)
    size = np.clip(np.exp(chance.normal(math.log(0.00042 + 0.0003 * strength), 0.42, count)), 0.0002, 0.0014)
    # Not two beads in one place: the smaller one is left out.
    order, taken, lines = np.argsort(-size), {}, []
    for i in order:
        place = middle[chosen[i]]
        cell = tuple(np.floor(place / 0.0024).astype(int))
        beside = [q for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) for q in taken.get((cell[0] + a, cell[1] + b, cell[2] + c), ())]
        if any(np.linalg.norm(place - q[0]) < (size[i] + q[1]) * 1.1 for q in beside):
            continue
        taken.setdefault(cell, []).append((place, size[i]))
        up = Vector(facing[chosen[i]])
        side = up.orthogonal().normalized() * 0.00004
        born = start + whole * 0.72 * float(chance.random()) ** 0.8
        lines.append(([Vector(place), Vector(place) + side], born, float(chance.uniform(1.2, 4.0)) * min(whole / 5, 1.0), 1e6, 1.0, 1.0, float(size[i])))
    beads = len(lines)
    runs = int(round(1 + 13 * strength)) if whole >= 1.2 else 0
    down = _head_down(rig, (first + last) / 2)
    likely = _wet_places(middle, where if body else 'FACE') * area * (middle[:, 2] > (1.2 if body else 1.6))
    for i in chance.choice(len(likely), runs, p=likely / likely.sum()) if runs else ():
        line = _run_down(tree, Vector(middle[i]), down, float(chance.uniform(0.03, 0.12)), chance, scale)
        if len(line) < 8:
            continue
        lasts = len(line) * _STEP / _SPEED * float(chance.uniform(0.7, 1.5))
        goes = start + whole * float(chance.uniform(0.12, 0.8))
        grows = min(float(chance.uniform(0.8, 1.8)), max(goes - start, 0.2))
        lines.append((line, goes - grows, grows, goes, lasts, float(chance.integers(2, 6)), float(chance.uniform(0.001, 0.0016))))
    obj = _drops_of(figure, "{:s} sweat".format(figure.name), lines, scale)
    return obj, beads, len(lines) - beads, float(size.min()) * 2000 * scale, max(line[6] for line in lines) * 2000 * scale


@_on_the_face_as_made
def tears(figure, first, last, strength, seed):
    """Tears that well up at the lower lids and run down the cheeks."""
    scene = bpy.context.scene
    rate = scene.render.fps / scene.render.fps_base
    rig, scale = _parts(figure)
    chance = np.random.default_rng(int(seed))
    tree, _middle, _facing, _area = _skin_from(figure, scale, 1.5)
    start, whole = first / rate, max((last - first) / rate, 0.5)
    down = _head_down(rig, (first + last) / 2)
    lines = []
    for sign in (1, -1):
        for n in range(1 + int(round(2 * strength))):
            x = face._EYE.x + (-0.004, 0.007, 0.001)[n % 3] + float(chance.normal(0, 0.0008))
            line = _run_down(tree, Vector((sign * x, -0.088, 1.6318)), down, float(chance.uniform(0.045, 0.085)), chance, scale)
            if len(line) < 8:
                continue
            goes = start + 0.5 + (whole * 0.75 * n / (1 + 2 * strength)) + float(chance.uniform(0, 0.35))
            lasts = len(line) * _STEP / 0.03 * float(chance.uniform(0.8, 1.3))
            lines.append((line, max(goes - 0.9, start), min(0.9, goes - start), goes, lasts, float(chance.integers(2, 4)), float(chance.uniform(0.0012, 0.0017))))
    if not lines:
        raise ToolError("no way for a tear was found on the face of {:s}".format(one_line(figure.name)))
    return _drops_of(figure, "{:s} tears".format(figure.name), lines, scale), len(lines)


# -----------------------------------------------------------------------------
# How the skin looks

def _skin_material(figure):
    """The material of the skin and its shader; a figure without one gets skin first. Also whether it was made just now."""
    material = next((slot.material for slot in figure.material_slots if slot.material is not None), None)
    fresh = material is None
    if fresh:
        details.add_skin({"name": figure.name})
        material = figure.material_slots[0].material
    material.use_nodes = True
    shader = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if shader is None:
        raise ToolError("the material of {:s} has no usual surface to shine or redden. Give it skin with add_skin first".format(one_line(figure.name)))
    return material, shader, fresh


def _share_node(tree, word):
    """How much a part of the skin is reached right now, as an output, and the value in it that is animated."""
    value = tree.nodes.get(word + " now")
    if value is None:
        value = tree.nodes.new("ShaderNodeValue")
        value.name = value.label = word + " now"
        where, both = tree.nodes.new("ShaderNodeAttribute"), tree.nodes.new("ShaderNodeMath")
        where.attribute_name, both.name, both.operation = "aratasi_" + word.lower(), word + " share", 'MULTIPLY'
        tree.links.new(where.outputs["Fac"], both.inputs[0])
        tree.links.new(value.outputs[0], both.inputs[1])
    return tree.nodes[word + " share"].outputs[0], value


def _mask(figure, word, values):
    data = figure.data
    kept = data.attributes.get("aratasi_" + word.lower()) or data.attributes.new("aratasi_" + word.lower(), 'FLOAT', 'POINT')
    kept.data.foreach_set("value", np.asarray(values, np.float32))


def _over_time(tree, value, rows):
    """Save the value of a node at frames: rows of (frame, value)."""
    path = 'nodes["{:s}"].outputs[0].default_value'.format(value.name)
    breeze._forget(tree, path)
    for frame, amount in rows:
        value.outputs[0].default_value = amount
        tree.keyframe_insert(path, frame=frame)


@_on_the_face_as_made
def shine(figure, first, last, strength, where, word="Wet"):
    """The skin gets wet from ``first`` to ``last``. Returns whether it had to get skin first."""
    material, shader, fresh = _skin_material(figure)
    tree = material.node_tree
    p = skeleton._points(figure.data) / float(figure.get("aratasi_scale", 1.0))
    mask = _wet_places(p, where) if where != 'EYES' else np.exp(-(((np.abs(p[:, 0]) - 0.033) / 0.012) ** 2 + ((p[:, 2] - 1.622) / 0.02) ** 2)) * (p[:, 1] < -0.03)
    _mask(figure, word, np.clip(mask * 1.6, 0, 1))
    share, value = _share_node(tree, word)
    if not any(link.from_socket == share for link in tree.links if link.to_socket == shader.inputs["Coat Weight"]):
        if shader.inputs["Coat Weight"].is_linked:  # Tears and sweat together: the wetter one counts.
            other = shader.inputs["Coat Weight"].links[0].from_socket
            most = tree.nodes.new("ShaderNodeMath")
            most.operation = 'MAXIMUM'
            tree.links.new(other, most.inputs[0])
            tree.links.new(share, most.inputs[1])
            share = most.outputs[0]
        tree.links.new(share, shader.inputs["Coat Weight"])
    shader.inputs["Coat Roughness"].default_value = 0.3
    shader.inputs["Coat IOR"].default_value = 1.333
    _over_time(tree, value, ((first, 0.0), (first + (last - first) * 0.7, 0.25 + 0.6 * strength)))
    _remember(figure, word, [first, last, strength, where])
    return fresh


@_on_the_face_as_made
def blush(figure, first, last, strength):
    """Cheeks, nose and ears redden from ``first`` to ``last``."""
    material, shader, fresh = _skin_material(figure)
    tree = material.node_tree
    p = skeleton._points(figure.data) / float(figure.get("aratasi_scale", 1.0))
    _mask(figure, "Blush", _red_places(p))
    share, value = _share_node(tree, "Blush")
    mix = tree.nodes.get("Blush color")
    if mix is None:
        mix = tree.nodes.new("ShaderNodeMix")
        mix.name, mix.data_type, mix.blend_type = "Blush color", 'RGBA', 'MULTIPLY'
        color = shader.inputs["Base Color"]
        a, b = (next(s for s in mix.inputs if s.enabled and s.name == key) for key in "AB")
        if color.is_linked:
            tree.links.new(color.links[0].from_socket, a)
        else:
            a.default_value = color.default_value
        b.default_value = (1.0, 0.36, 0.38, 1.0)
        tree.links.new(share, next(s for s in mix.inputs if s.enabled and s.name == "Factor"))
        tree.links.new(next(s for s in mix.outputs if s.enabled), color)
    _over_time(tree, value, ((first, 0.0), (last, 0.2 + 0.7 * strength)))
    _remember(figure, "Blush", [first, last, strength, ""])
    return fresh


def _remember(figure, word, how):
    kept = json.loads(figure.get(_KEPT, "{}"))
    kept[word] = how
    figure[_KEPT] = json.dumps(kept)


def again(figure):
    """After the material of a skin was made anew: what made it shine or redden comes back."""
    for word, (first, last, strength, where) in json.loads(figure.get(_KEPT, "{}")).items():
        if word == "Blush":
            blush(figure, first, last, strength)
        else:
            shine(figure, first, last, strength, where, word)


def dry(figure):
    """Take sweat, tears and blush away."""
    gone = []
    for word in ("sweat", "tears"):
        obj = bpy.data.objects.get("{:s} {:s}".format(figure.name, word))
        if obj is not None:
            data = obj.data
            bpy.data.objects.remove(obj)
            bpy.data.hair_curves.remove(data)
            gone.append(word)
    for slot in figure.material_slots:
        for node in slot.material.node_tree.nodes if slot.material is not None and slot.material.node_tree else ():
            if node.name in {"Wet now", "Tears now", "Blush now"}:
                breeze._forget(slot.material.node_tree, 'nodes["{:s}"]'.format(node.name))
                node.outputs[0].default_value = 0.0
                gone.append("shine" if node.name != "Blush now" else "blush")
    figure[_KEPT] = "{}"
    return gone


def measured(figure, obj, frame):
    """How far the middles of the drops are from the skin at a frame, at most, in metres, and how many are seen."""
    points = acting._skin_at(skeleton.of(figure), frame) if skeleton.of(figure) is not None else None
    bpy.context.scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    places = [np.array(i.matrix_world.translation) for i in depsgraph.object_instances if i.is_instance and i.parent is not None and i.parent.original == obj and
              (i.matrix_world.to_3x3().median_scale < 0.02 * obj.matrix_world.median_scale)]  # The traces are one more, as large as life.
    if points is None or not places:
        return 0.0, len(places)
    from mathutils.bvhtree import BVHTree
    skin = face._Skin(figure.data, np.asarray(points, float))
    rig = skeleton.of(figure)
    into = np.array(rig.matrix_world.inverted())
    places = np.array(places) @ into[:3, :3].T + into[:3, 3]
    low, high = places.min(axis=0) - 0.01, places.max(axis=0) + 0.01
    inside = ((skin.points > low) & (skin.points < high)).all(axis=1)
    faces = np.flatnonzero(inside[skin.corner[skin.start]] & (skin.total == 4))
    corners = skin.corner[skin.start[faces][:, None] + np.arange(4)]
    known, where = np.unique(corners, return_inverse=True)
    tree = BVHTree.FromPolygons(skin.points[known].tolist(), where.reshape(-1, 4).tolist())
    return max(tree.find_nearest(place)[3] for place in places), len(places)
