# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Magic and energy: beams, lightning, balls of plasma, shields, portals, glowing around somebody, holograms, and things that
dissolve or appear. They shine by themselves, light what is near them, and follow the things they belong to.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import weave
from . import blast, breeze, bursts

def shine():
    """What looks the same in a night scene, whose picture is made brighter, as by day."""
    return 2.0 ** -bpy.context.scene.view_settings.exposure


HELD = "aratasi_was"  # On a thing whose materials an effect has changed: their names before.


def _seconds(w, first):
    """Seconds since ``first``, in a shape made of nodes."""
    return w.math('SUBTRACT', w.node('GeometryNodeInputSceneTime').outputs["Seconds"], first / bursts.rate())


def _on(w, now, seconds, comes=0.12, goes=0.25):
    """1 while it lasts, softly up from 0 and down again."""
    return w.math('MULTIPLY', w.ramp(now, 0.0, comes), w.ramp(now, seconds, max(seconds - goes, comes)))


def _shapes(title, name):
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.is_modifier = True
    tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    obj = bursts.put(name, bpy.data.meshes.new(name), title)
    obj.modifiers.new(name, 'NODES').node_group = tree
    return obj, tree, weave.Weave(tree)


def _finish(tree, geometry):
    out = tree.nodes.new('NodeGroupOutput')
    tree.links.new(geometry, out.inputs[0])


def _light_material(name, color, strength, *, core=True, soft=1.6, see=1.0):
    """Light without a surface: bright where one looks into its depth, gone at its edge."""
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    facing = w.node('ShaderNodeLayerWeight', (("Blend", 0.5),)).outputs["Facing"]
    deep = w.math('POWER', w.math('SUBTRACT', 1.0, facing), soft)
    own = w.node('ShaderNodeAttribute', attribute_name="aratasi_glow").outputs["Fac"]
    white = w.mix(w.math('POWER', deep, 3.0), color, tuple(0.35 * c + 0.65 for c in color)) if core else (*color, 1.0)
    light = w.node('ShaderNodeEmission', (("Color", white), ("Strength", w.math('MULTIPLY', w.math('MULTIPLY', deep, own), strength)))).outputs[0]
    clear = w.node('ShaderNodeBsdfTransparent').outputs[0]
    both = w.node('ShaderNodeAddShader', ((0, light), (1, clear))).outputs[0]
    if see < 1:
        both = w.node('ShaderNodeMixShader', ((0, w.math('MULTIPLY', w.math('MULTIPLY', deep, own), 1 - see)), (1, both), (2, light))).outputs[0]
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(both, out.inputs["Surface"])
    material.surface_render_method = 'BLENDED'
    material.use_backface_culling = True
    return material


def _glow_on(w, geometry, value):
    """How brightly it shines at this moment, for its material."""
    kept = w.node('GeometryNodeStoreNamedAttribute', ((0, geometry),), data_type='FLOAT', domain='POINT')
    next(s for s in kept.inputs if s.name == "Name").default_value = "aratasi_glow"
    w.tree.links.new(value, next(s for s in kept.inputs if s.enabled and s.name == "Value"))
    return kept.outputs[0]


def _end(w, what):
    """A place: a point, or the middle of a thing, wherever that is at the moment."""
    if isinstance(what, bpy.types.Object):
        info = w.node('GeometryNodeObjectInfo', ((0, what),), transform_space='RELATIVE')
        middle = sum((Vector(c) for c in what.bound_box), Vector()) / 8 if what.type in {'MESH', 'CURVE', 'FONT', 'META', 'SURFACE'} else Vector()
        return w.node('FunctionNodeTransformPoint', ((0, tuple(middle)), (1, info.outputs["Transform"]))).outputs[0]
    return w.vector('ADD', tuple(what), (0, 0, 0))


def _line(w, a, b, points):
    line = w.node('GeometryNodeCurvePrimitiveLine', (("Start", a), ("End", b))).outputs[0]
    return w.node('GeometryNodeResampleCurve', (("Curve", line), ("Count", points))).outputs[0]


def _tube(w, curve, wide, material, sides=12):
    ring = w.node('GeometryNodeCurvePrimitiveCircle', (("Resolution", sides), ("Radius", 1.0))).outputs[0]
    tube = w.node('GeometryNodeCurveToMesh', (("Curve", curve), ("Profile Curve", ring)))
    tube.inputs["Scale"].default_value = 1.0
    w.tree.links.new(wide, tube.inputs["Scale"]) if isinstance(wide, bpy.types.NodeSocket) else setattr(tube.inputs["Scale"], "default_value", wide)
    smooth = w.node('GeometryNodeSetShadeSmooth', ((0, tube.outputs[0]),)).outputs[0]
    return w.node('GeometryNodeSetMaterial', (("Geometry", smooth), ("Material", material))).outputs[0]


def _join(w, parts):
    joined = w.node('GeometryNodeJoinGeometry')
    for part in reversed(parts):
        w.tree.links.new(part, joined.inputs[0])
    return joined.outputs[0]


def beam(title, name, a, b, first, seconds, *, wide=0.05, color=(0.2, 0.5, 1.0), strength=1.0, seed=1):
    """A straight ray from ``a`` to ``b``, which may be things that move. It shoots out, trembles, and goes out."""
    obj, tree, w = _shapes(title, name)
    now = _seconds(w, first)
    on = _on(w, now, seconds, 0.05, 0.2)
    start, goal = _end(w, a), _end(w, b)
    reach = w.math('MINIMUM', w.math('MAXIMUM', w.math('DIVIDE', now, 0.09), 0.001), 1.0)
    tip = w.vector('ADD', start, w.scaled(w.vector('SUBTRACT', goal, start), reach))
    curve = _line(w, start, tip, 48)
    along = w.node('GeometryNodeSplineParameter').outputs["Length"]
    flow = w.out('ShaderNodeCombineXYZ', ((0, w.math('SUBTRACT', w.math('MULTIPLY', along, 0.35 / wide), w.math('MULTIPLY', now, 22.0))), (1, float(seed))))
    wave = w.noise(flow, 1.0, 2.0, 0.5)
    fast = w.math('ADD', 0.86, w.math('MULTIPLY', w.math('SINE', w.math('MULTIPLY', now, 71.0)), 0.14))
    parts = []
    for share, shine, material in ((0.32, 1.0, _light_material(name + " core", tuple(0.45 * c + 0.55 for c in color), 9 * strength, soft=0.4)),
                                   (1.0, 1.0, _light_material(name + " glow", color, 2.2 * strength, core=False, soft=1.8)),
                                   (2.6, 1.0, _light_material(name + " haze", color, 0.45 * strength, core=False, soft=2.6))):
        size = w.math('MULTIPLY', w.math('MULTIPLY', w.math('ADD', 0.72, w.math('MULTIPLY', wave, 0.55)), wide * share), w.math('MULTIPLY', on, fast))
        parts.append(_glow_on(w, _tube(w, curve, size, material), w.math('MULTIPLY', on, shine)))
    _finish(tree, _join(w, parts))
    return obj


def bolt(title, name, a, b, first, seconds, *, wide=0.012, color=(0.45, 0.6, 1.0), strength=1.0, seed=1, arms=6, jumps=14.0, bent=0.16):
    """Lightning from ``a`` to ``b``: a jagged line with branches that takes another way many times a second."""
    obj, tree, w = _shapes(title, name)
    now = _seconds(w, first)
    alive = w.math('MULTIPLY', w.math('GREATER_THAN', now, 0.0), w.math('LESS_THAN', now, seconds))
    turn = w.math('FLOOR', w.math('MULTIPLY', now, jumps))
    fresh = w.math('FRACT', w.math('MULTIPLY', now, jumps))
    start, goal = _end(w, a), _end(w, b)
    way = w.vector('SUBTRACT', goal, start)
    long_ = w.node('ShaderNodeVectorMath', ((0, way),), operation='LENGTH').outputs["Value"]
    core = _light_material(name + " core", tuple(0.4 * c + 0.6 for c in color), 12 * strength, soft=0.3)
    glow = _light_material(name + " glow", color, 1.3 * strength, core=False, soft=2.2)
    parts = []

    def jagged(curve, number, much):
        """The line pushed to the sides, much in long waves and a little in short ones, and not at its beginning."""
        share = w.node('GeometryNodeSplineParameter').outputs["Factor"]
        where = w.out('ShaderNodeCombineXYZ', ((0, w.math('MULTIPLY', share, 4.0)), (1, w.math('ADD', w.math('MULTIPLY', turn, 7.31), 13.7 * number + 5.3 * seed))))
        noise = w.node('ShaderNodeTexNoise', (("Vector", where), ("Scale", 1.0), ("Detail", 5.0), ("Roughness", 0.68))).outputs["Color"]
        push = w.scaled(w.vector('SUBTRACT', noise, (0.5, 0.5, 0.5)), w.math('MULTIPLY', long_, much))
        hold = w.math('SINE', w.math('MULTIPLY', share, math.pi)) if number == 0 else w.math('MINIMUM', w.math('MULTIPLY', share, 3.0), 1.0)
        moved = w.node('GeometryNodeSetPosition', (("Geometry", curve), ("Offset", w.scaled(push, hold))))
        return moved.outputs[0]

    main = jagged(_line(w, start, goal, 90), 0, bent * 4)
    lines = [(main, 1.0)]
    for i in range(arms):
        chance = [w.node('ShaderNodeTexWhiteNoise', ((1, w.math('ADD', w.math('MULTIPLY', turn, 3.17), 41.3 * (i + 1) + 9.1 * j + seed)),), noise_dimensions='1D').outputs for j in range(3)]
        at = w.math('ADD', w.math('MULTIPLY', chance[0][0], 0.7), 0.12)
        root = w.node('GeometryNodeSampleCurve', (("Curves", main), ("Factor", at)), mode='FACTOR').outputs["Position"]
        side = w.scaled(w.vector('SUBTRACT', chance[1][1], (0.5, 0.5, 0.5)), w.math('MULTIPLY', long_, 0.55))
        tip = w.vector('ADD', w.vector('ADD', root, side), w.scaled(way, w.math('MULTIPLY', chance[2][0], 0.28)))
        lines.append((jagged(_line(w, root, tip, 32), i + 1, bent * 1.6), 0.45))
    blink = w.math('MULTIPLY', alive, w.math('SUBTRACT', 1.0, w.math('MULTIPLY', fresh, 0.55)))
    for number, (line, share) in enumerate(lines):
        thin = w.math('SUBTRACT', 1.0, w.math('MULTIPLY', w.node('GeometryNodeSplineParameter').outputs["Factor"], 0.85)) if number else 1.0
        for size, material in ((wide * share, core), (wide * share * 6, glow)):
            size = w.math('MULTIPLY', w.math('MULTIPLY', thin, alive), size)
            parts.append(_glow_on(w, _tube(w, line, size, material, 8 if size is not None else 6), blink))
    _finish(tree, _join(w, parts))
    return obj


def ball(title, name, at, size, first, seconds, *, color=(0.25, 0.55, 1.0), strength=1.0, seed=1):
    """A ball of plasma: a bright heart, a skin that boils, and a haze around it. It can be moved like any other thing."""
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    age = blast._clock(tree, w, first, 1.0)
    place = w.node('ShaderNodeTexCoord').outputs["Object"]
    flow = w.vector('ADD', w.scaled(place, 1 / size), w.out('ShaderNodeCombineXYZ', ((0, 3.1 * seed), (1, w.math('MULTIPLY', age, 0.5)), (2, w.math('MULTIPLY', age, -1.1)))))
    bent = w.node('ShaderNodeTexNoise', (("Vector", flow), ("Scale", 1.6), ("Detail", 3.0))).outputs["Color"]
    veins = w.math('ABSOLUTE', w.math('SUBTRACT', w.noise(w.vector('ADD', flow, bent), 2.6, 4.0, 0.55), 0.5))
    veins = w.math('POWER', w.math('MAXIMUM', w.math('SUBTRACT', 1.0, w.math('MULTIPLY', veins, 7.0)), 0.0), 1.6)
    facing = w.math('SUBTRACT', 1.0, w.node('ShaderNodeLayerWeight', (("Blend", 0.5),)).outputs["Facing"])
    much = w.math('ADD', w.math('MULTIPLY', veins, 1.0), w.math('MULTIPLY', w.math('POWER', facing, 2.2), 0.75))
    tone = w.mix(w.math('MINIMUM', w.math('MULTIPLY', w.math('POWER', much, 2.0), 0.42), 1.0), color, tuple(0.35 * c + 0.65 for c in color))
    light = w.node('ShaderNodeEmission', (("Color", tone), ("Strength", w.math('MULTIPLY', w.math('ADD', much, 0.12), 2.6 * strength)))).outputs[0]
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(light, out.inputs["Surface"])
    mesh = _sphere(name, size, 4)
    mesh.materials.append(material)
    obj = bursts.put(name, mesh, title)
    obj.location = at
    haze = bursts.put(name + " haze", _sphere(name + " haze", size * 1.9, 4), title)
    haze.data.materials.append(_light_material(name + " haze", color, 0.55 * strength, core=False, soft=3.4))
    _even(haze.data)
    haze.parent = obj
    lamp = blast.flash(title, name + " light", (0, 0, 0), size, first, color=color, strength=0.5 * strength, curve=_steady(seconds))
    lamp.parent = obj
    frames = np.arange(first - 1, math.ceil(first + seconds * bursts.rate()) + 1)
    t = (frames - first) / bursts.rate()
    grown = np.clip(t / 0.25, 0, 1) * np.clip((seconds - t) / 0.2, 0, 1)
    grown = np.maximum(grown * (1 + 0.035 * np.sin(t * 21) + 0.02 * np.sin(t * 47)), 1e-4)
    breeze._write(obj, "scale", frames, np.repeat(grown[:, None], 3, axis=1), 1e-3)
    return obj


def _steady(seconds):
    return [(0.0, 0.0), (0.25, 1.0), (max(seconds - 0.2, 0.3), 1.0), (max(seconds, 0.35), 0.0)]


def _sphere(name, size, fine):
    import bmesh
    form = bmesh.new()
    bmesh.ops.create_icosphere(form, subdivisions=fine, radius=size)
    mesh = bpy.data.meshes.new(name)
    form.to_mesh(mesh)
    form.free()
    mesh.shade_smooth()
    return mesh


def _cells(name, size):
    """A ball of six-sided cells: around each point of a finely divided ball, through the middles of the faces that meet there."""
    ball_ = _sphere(name, 1.0, 3)
    corners = np.empty(len(ball_.vertices) * 3, np.float32)
    ball_.vertices.foreach_get("co", corners)
    corners = corners.reshape(-1, 3).astype(float)
    faces = np.array([tuple(face.vertices) for face in ball_.polygons])
    bpy.data.meshes.remove(ball_)
    middles = corners[faces].mean(axis=1)
    middles /= np.linalg.norm(middles, axis=1, keepdims=True)
    around = {}
    for number, face in enumerate(faces):
        for i in range(3):  # Going round a corner, one face follows the other across the edge between them.
            around.setdefault(int(face[i]), {})[int(face[(i + 1) % 3])] = int(face[(i + 2) % 3]), number
    triangles, first = [], len(corners)
    for corner, steps in around.items():
        for _next, (other, number) in steps.items():
            triangles.append((corner, first + number, first + steps[other][1]))
    mesh = bpy.data.meshes.new(name)
    points = np.concatenate([corners, middles]) * size
    mesh.from_pydata(points.tolist(), [], triangles)
    mesh.shade_smooth()
    mesh.attributes.new("aratasi_rim", 'FLOAT', 'POINT').data.foreach_set("value", np.concatenate([np.zeros(first), np.ones(len(middles))]).astype(np.float32))
    return mesh


def _even(mesh, value=1.0):
    mesh.attributes.new("aratasi_glow", 'FLOAT', 'POINT').data.foreach_set("value", np.full(len(mesh.vertices), value, np.float32))


def shield(title, name, around, size, first, seconds, *, color=(0.2, 0.6, 1.0), strength=1.0, hits=(), seed=1):
    """A dome or ball of force around a thing or place, of six-sided cells, that lights up where it is hit: ``hits`` are (frame, point)."""
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    age = blast._clock(tree, w, first, 1.0)
    place = w.scaled(w.node('ShaderNodeTexCoord').outputs["Object"], 1 / size)
    lines = w.ramp(w.node('ShaderNodeAttribute', attribute_name="aratasi_rim").outputs["Fac"], 0.86, 0.97)
    facing = w.node('ShaderNodeLayerWeight', (("Blend", 0.35),)).outputs["Facing"]
    rim = w.math('POWER', facing, 2.5)
    height = w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs[2]
    sweep = w.ramp(w.math('ABSOLUTE', w.math('SUBTRACT', height, w.math('SUBTRACT', w.math('MULTIPLY', w.math('FRACT', w.math('MULTIPLY', age, 0.28)), 2.8), 1.4))), 0.16, 0.0)
    shows = w.math('MULTIPLY', w.ramp(age, 0.0, 0.45), w.ramp(age, seconds, max(seconds - 0.4, 0.5)))
    much = w.math('ADD', w.math('MULTIPLY', rim, 1.0), w.math('MULTIPLY', lines, w.math('ADD', 0.10, w.math('MULTIPLY', sweep, 0.55))))
    for frame, spot in hits:
        since = w.math('SUBTRACT', age, (frame - first) / bursts.rate())
        away = w.node('ShaderNodeVectorMath', ((0, place), (1, tuple(Vector(spot).normalized()))), operation='DISTANCE').outputs["Value"]
        ring = w.ramp(w.math('ABSOLUTE', w.math('SUBTRACT', away, w.math('MULTIPLY', since, 2.2))), 0.22, 0.0)
        near = w.ramp(away, 1.1, 0.0)
        struck = w.math('MULTIPLY', w.math('GREATER_THAN', since, 0.0), w.math('EXPONENT', w.math('MULTIPLY', since, -4.2)))
        wave = w.math('MULTIPLY', w.math('ADD', w.math('MULTIPLY', ring, 1.3), w.math('MULTIPLY', near, w.math('ADD', 0.35, w.math('MULTIPLY', lines, 2.5)))), struck)
        much = w.math('ADD', much, w.math('MULTIPLY', wave, 2.0))
    much = w.math('MULTIPLY', much, shows)
    light = w.node('ShaderNodeEmission', (("Color", w.mix(w.math('MINIMUM', w.math('MULTIPLY', much, 0.3), 0.6), color, (1.0, 1.0, 1.0))), ("Strength", w.math('MULTIPLY', much, 1.5 * strength)))).outputs[0]
    both = w.node('ShaderNodeAddShader', ((0, light), (1, w.node('ShaderNodeBsdfTransparent').outputs[0]))).outputs[0]
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(both, out.inputs["Surface"])
    material.surface_render_method = 'BLENDED'
    mesh = _cells(name, size)
    mesh.materials.append(material)
    obj = bursts.put(name, mesh, title)
    obj.hide_select = True
    obj.location = around
    return obj


def portal(title, name, at, facing, size, first, seconds, *, color=(1.0, 0.42, 0.08), strength=1.0, seed=1):
    """A round opening of whirling light that stands upright and looks to ``facing``. It opens, turns, and closes."""
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    age = blast._clock(tree, w, first, 1.0)
    place = w.scaled(w.node('ShaderNodeTexCoord').outputs["Object"], 1 / size)
    flat = w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs
    far = w.node('ShaderNodeVectorMath', ((0, place),), operation='LENGTH').outputs["Value"]
    angle = w.math('ARCTAN2', flat[1], flat[0])
    turned = w.math('ADD', w.math('SUBTRACT', angle, w.math('MULTIPLY', age, 1.9)), w.math('MULTIPLY', w.math('LOGARITHM', w.math('ADD', far, 0.05), 2.718), 2.6))
    whirl = w.out('ShaderNodeCombineXYZ', ((0, w.math('MULTIPLY', w.math('COSINE', turned), 1.4)), (1, w.math('MULTIPLY', w.math('SINE', turned), 1.4)), (2, w.math('ADD', w.math('MULTIPLY', far, 1.6), w.math('ADD', w.math('MULTIPLY', age, 0.5), 7.7 * seed)))))
    arms = w.noise(whirl, 1.7, 6.0, 0.62)
    ring = w.math('EXPONENT', w.math('MULTIPLY', w.math('POWER', w.math('DIVIDE', w.math('SUBTRACT', far, w.math('ADD', 0.80, w.math('MULTIPLY', w.math('SUBTRACT', arms, 0.5), 0.22))), 0.075), 2.0), -1.0))
    inner = w.math('MULTIPLY', w.ramp(far, 0.86, 0.70), w.math('MULTIPLY', w.math('POWER', arms, 3.0), 2.2))
    edge = w.ramp(far, 1.0, 0.86)
    much = w.math('MULTIPLY', w.math('ADD', w.math('MULTIPLY', ring, 2.4), inner), edge)
    tone = w.mix(w.math('MINIMUM', w.math('MULTIPLY', w.math('POWER', much, 2.0), 0.14), 0.8), color, tuple(0.4 * c + 0.6 for c in color))
    light = w.node('ShaderNodeEmission', (("Color", tone), ("Strength", w.math('MULTIPLY', much, 2.1 * strength)))).outputs[0]
    clear = w.node('ShaderNodeBsdfTransparent').outputs[0]
    seen = w.math('MULTIPLY', edge, w.math('MAXIMUM', w.ramp(far, 0.90, 0.78), w.math('MINIMUM', ring, 1.0)))
    both = w.node('ShaderNodeMixShader', ((0, seen), (1, clear), (2, light))).outputs[0]
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(both, out.inputs["Surface"])
    material.surface_render_method = 'BLENDED'
    import bmesh
    form = bmesh.new()
    bmesh.ops.create_circle(form, cap_ends=True, cap_tris=True, segments=72, radius=size)
    mesh = bpy.data.meshes.new(name)
    form.to_mesh(mesh)
    form.free()
    mesh.materials.append(material)
    obj = bursts.put(name, mesh, title)
    obj.location = at
    obj.rotation_euler = Vector(facing).to_track_quat('Z', 'Y').to_euler()
    frames = np.arange(first - 1, math.ceil(first + seconds * bursts.rate()) + 1)
    t = (frames - first) / bursts.rate()
    opens = np.clip(t / 0.7, 0, 1)
    wide = (1 - (1 - opens) ** 3 * np.cos(opens * 5.5)) * np.clip((seconds - t) / 0.4, 0, 1) ** 0.6
    breeze._write(obj, "scale", frames, np.repeat(np.maximum(wide, 1e-4)[:, None], 3, axis=1), 1e-3)
    lamp = blast.flash(title, name + " light", Vector(at) + Vector(facing).normalized() * 0.35 * size, size, first, color=color, strength=0.45 * strength, curve=_steady(seconds))
    return obj, lamp


def aura(title, name, things, first, seconds, *, size, color=(0.3, 0.6, 1.0), strength=1.0, seed=1):
    """Light that burns around things like flames and moves with them, also with somebody who walks."""
    obj, tree, w = _shapes(title, name)
    now = _seconds(w, first)
    on = _on(w, now, seconds, 0.5, 0.5)
    shapes = []
    for thing in things:
        info = w.node('GeometryNodeObjectInfo', ((0, thing),), transform_space='RELATIVE')
        shapes.append(info.outputs["Geometry"])
    whole = _join(w, shapes)
    parts = []
    for number, (far, power, soft) in enumerate(((0.022, 2.4, 0.9), (0.055, 1.0, 1.6))):
        place = w.node('GeometryNodeInputPosition').outputs[0]
        rise = w.out('ShaderNodeCombineXYZ', ((2, w.math('MULTIPLY', now, -1.6 * size)), (0, 3.3 * seed + number)))
        licks = w.noise(w.vector('MULTIPLY', w.vector('ADD', place, rise), (1.0, 1.0, 0.45)), 7.0 / size, 3.0, 0.6)
        licks = w.math('MAXIMUM', w.math('SUBTRACT', w.math('MULTIPLY', licks, 2.0), 0.55), 0.05)
        out = w.scaled(w.node('GeometryNodeInputNormal').outputs[0], w.math('MULTIPLY', w.math('MULTIPLY', licks, on), far * size))
        up = w.out('ShaderNodeCombineXYZ', ((2, w.math('MULTIPLY', w.math('MULTIPLY', w.math('POWER', licks, 2.0), on), far * size * 1.1)),))
        moved = w.node('GeometryNodeSetPosition', (("Geometry", whole), ("Offset", w.vector('ADD', out, up)))).outputs[0]
        material = _rim_material("{:s} {:d}".format(name, number + 1), color, power * strength, soft)
        moved = w.node('GeometryNodeSetMaterial', (("Geometry", moved), ("Material", material))).outputs[0]
        parts.append(_glow_on(w, moved, w.math('MULTIPLY', w.math('MINIMUM', licks, 1.3), on)))
    shown = w.node('GeometryNodeSwitch', ((0, w.math('GREATER_THAN', on, 0.0)), (2, _join(w, parts))), input_type='GEOMETRY').outputs[0]
    _finish(tree, shown)
    return obj


def _rim_material(name, color, strength, soft):
    """Light at the outline of a shape, where one looks along its surface."""
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    facing = w.node('ShaderNodeLayerWeight', (("Blend", 0.5),)).outputs["Facing"]
    own = w.node('ShaderNodeAttribute', attribute_name="aratasi_glow").outputs["Fac"]
    much = w.math('MULTIPLY', w.math('POWER', facing, 1.0 + soft), w.math('MULTIPLY', own, 3.0 * strength))
    light = w.node('ShaderNodeEmission', (("Color", (*color, 1)), ("Strength", much))).outputs[0]
    both = w.node('ShaderNodeAddShader', ((0, light), (1, w.node('ShaderNodeBsdfTransparent').outputs[0]))).outputs[0]
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(both, out.inputs["Surface"])
    material.surface_render_method = 'BLENDED'
    material.use_backface_culling = True
    return material


# -----------------------------------------------------------------------------
# What changes the look of a thing itself

def _own_materials(obj):
    """Copies of its materials, so that nothing else that shares them changes, with the old ones remembered."""
    if HELD in obj:
        give_back(obj)
    names, made = [], []
    bare = not obj.material_slots
    if bare:
        obj.data.materials.append(None)
    for slot in obj.material_slots:
        names.append((slot.material.name if slot.material is not None else "", "NEW" if bare else slot.link))
        if slot.material is not None:
            slot.material.use_fake_user = slot.material.use_fake_user or slot.material.users == 1
        new = slot.material.copy() if slot.material is not None else weave.material("Plain", (0.8, 0.8, 0.8))[0]
        if new.node_tree is None:
            new.use_nodes = True
        new.use_fake_user = False
        slot.link = 'OBJECT'
        slot.material = new
        made.append(new)
    obj[HELD] = [part for row in names for part in row]
    return made


def give_back(obj):
    """The materials it had before the effect."""
    held = list(obj.get(HELD, ()))
    for slot, name, link in zip(obj.material_slots, held[::2], held[1::2]):
        new = slot.material
        slot.material = None
        slot.link = 'DATA' if link == "NEW" else link
        if link != "NEW":
            slot.material = bpy.data.materials.get(name) if name else None
        if new is not None and not new.users:
            bpy.data.materials.remove(new)
    if held[1::2] == ["NEW"] and len(obj.data.materials) == 1:
        obj.data.materials.clear()  # Not pop: the thing itself would keep an empty place for it.
    if HELD in obj:
        del obj[HELD]


def hologram(title, obj, first, seconds, *, color=(0.15, 0.75, 1.0), strength=1.0):
    """The thing itself as a picture of light: thin lines that run over it, a bright outline, and now and then a tremble."""
    for material in _own_materials(obj):
        tree = material.node_tree
        w = weave.Weave(tree)
        out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
        before = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].is_linked else None
        age = blast._clock(tree, w, first, 1.0)
        height = w.node('ShaderNodeSeparateXYZ', ((0, w.node('ShaderNodeNewGeometry').outputs["Position"]),)).outputs[2]
        size = max(max(obj.dimensions), 1e-6)
        lines = w.math('ADD', 0.55, w.math('MULTIPLY', w.math('SINE', w.math('ADD', w.math('MULTIPLY', height, 2 * math.pi * 70 / size), w.math('MULTIPLY', age, 9.0))), 0.45))
        band = w.ramp(w.math('ABSOLUTE', w.math('SUBTRACT', w.math('FRACT', w.math('SUBTRACT', w.math('DIVIDE', height, size), w.math('MULTIPLY', age, 0.35))), 0.5)), 0.07, 0.0)
        rim = w.math('POWER', w.node('ShaderNodeLayerWeight', (("Blend", 0.5),)).outputs["Facing"], 2.0)
        flicker = w.math('ADD', 0.82, w.math('MULTIPLY', w.node('ShaderNodeTexWhiteNoise', ((1, w.math('FLOOR', w.math('MULTIPLY', age, 12.0))),), noise_dimensions='1D').outputs[0], 0.18))
        much = w.math('MULTIPLY', w.math('ADD', w.math('MULTIPLY', lines, w.math('ADD', 0.22, w.math('MULTIPLY', rim, 1.7))), w.math('MULTIPLY', band, 0.5)), flicker)
        light = w.node('ShaderNodeEmission', (("Color", (*color, 1)), ("Strength", w.math('MULTIPLY', much, 1.6 * strength)))).outputs[0]
        ghost = w.node('ShaderNodeAddShader', ((0, light), (1, w.node('ShaderNodeBsdfTransparent', (("Color", tuple(0.55 + 0.3 * c for c in color) + (1,)),)).outputs[0]))).outputs[0]
        on = w.math('MULTIPLY', w.ramp(age, 0.0, 0.3), w.ramp(age, seconds, max(seconds - 0.3, 0.31)))
        mixed = w.node('ShaderNodeMixShader', ((0, on), (1, before) if before is not None else (1, ghost), (2, ghost))).outputs[0]
        tree.links.new(mixed, out.inputs["Surface"])
        material.surface_render_method = 'BLENDED'
        material.use_backface_culling = True
    obj["aratasi_effect_on"] = title


def dissolve(title, obj, first, seconds, *, color=(1.0, 0.45, 0.1), strength=1.0, appears=False, seed=1, upward=True, span=None):
    """
    A thing goes to nothing, or comes out of nothing, along a ragged glowing edge that passes over it. Returns points on it and
    the second at which the edge passes each of them, for what flies off. ``span`` is the lowest point, the height and the size of
    the whole, if this is only a part of it, so that one edge passes over all of them.
    """
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    low, high = min(c.z for c in corners), max(c.z for c in corners)
    low, tall, size = span or (low, max(high - low, 1e-6), max(max(obj.dimensions), 1e-6))
    for material in _own_materials(obj):
        tree = material.node_tree
        w = weave.Weave(tree)
        out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
        before = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].is_linked else w.node('ShaderNodeBsdfPrincipled').outputs[0]
        age = blast._clock(tree, w, first, 1.0)
        place = w.node('ShaderNodeNewGeometry').outputs["Position"]
        height = w.math('DIVIDE', w.math('SUBTRACT', w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs[2], low), tall)
        if not upward:
            height = w.math('SUBTRACT', 1.0, height)
        ragged = w.noise(w.vector('ADD', place, (3.1 * seed, 0, 0)), 5.0 / size, 5.0, 0.62)
        front = w.math('ADD', w.math('MULTIPLY', height, 0.72), w.math('MULTIPLY', ragged, 0.36))  # From 0 to about 1.05.
        passed = w.math('SUBTRACT', w.math('MULTIPLY', w.math('DIVIDE', age, seconds), 1.12), front)  # Above 0 where the edge has been.
        there = w.math('LESS_THAN', passed, 0.0) if not appears else w.math('GREATER_THAN', passed, 0.0)
        near = w.ramp(w.math('ABSOLUTE', passed), 0.045, 0.0)
        moving = w.math('MULTIPLY', w.math('GREATER_THAN', age, 0.0), w.math('LESS_THAN', age, seconds))
        near = w.math('MULTIPLY', near, moving)
        light = w.node('ShaderNodeEmission', (("Color", w.mix(w.math('POWER', near, 3.0), color, tuple(0.5 * c + 0.5 for c in color))), ("Strength", w.math('MULTIPLY', near, 5.0 * strength)))).outputs[0]
        both = w.node('ShaderNodeAddShader', ((0, before), (1, light))).outputs[0]
        mixed = w.node('ShaderNodeMixShader', ((0, there), (1, w.node('ShaderNodeBsdfTransparent').outputs[0]), (2, both))).outputs[0]
        tree.links.new(mixed, out.inputs["Surface"])
        material.surface_render_method = 'DITHERED'
        material.use_transparent_shadow = True
    obj["aratasi_effect_on"] = title
    return low, tall, size
