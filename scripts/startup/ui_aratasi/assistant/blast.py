# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Explosions: a ball of fire that becomes smoke, the flash that lights everything around, and the camera that trembles.

The fire and the smoke are worked out from formulas and not by a simulation. So they are there at once, are the same each time,
and can be as large as a finger or as a city.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import lighting, motion, weave
from . import breeze, bursts, lamps

SHAKES = "aratasi shake"  # The name of what makes a camera tremble, with the name of the effect behind it.


def pace(size):
    """Large things look slow. The time, in seconds, in which an explosion of this radius has mostly spread."""
    return 0.16 * math.sqrt(size)


def _clock(tree, w, first, unit):
    """Time since the beginning, in ``unit`` seconds, as an output that follows the frames."""
    node = tree.nodes.new('ShaderNodeValue')
    node.name = node.label = "Age"
    socket, rate = node.outputs[0], bursts.rate()
    for frame, value in ((first, 0.0), (first + 10 * rate, 10.0 / unit)):
        socket.default_value = value
        socket.keyframe_insert("default_value", frame=frame)
    for curve in breeze._bag_of(tree).fcurves:
        curve.extrapolation = 'LINEAR'
        for point in curve.keyframe_points:
            point.interpolation = 'LINEAR'
    return w.math('MAXIMUM', socket, 0.0)


def fireball(title, name, at, size, first, *, hot=True, color=(0.34, 0.31, 0.29), seed=1, lasts=None, rises=1.0, dense=1.0, bright=1.0):
    """Fire that turns into smoke, or a puff of dust if it is not ``hot``. ``size`` is its radius when it has spread."""
    material, w, shader = weave.material(name, (0.9, 0.45, 0.12) if hot else color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    unit = pace(size)
    lasts = lasts or (26.0 * unit if hot else 14.0 * unit)
    age = _clock(tree, w, first, unit)
    place = w.node('ShaderNodeTexCoord').outputs["Object"]
    p = w.scaled(place, 1 / size)
    grown = w.math('SUBTRACT', 1.0, w.math('EXPONENT', w.math('MULTIPLY', age, -1.0 if hot else -0.55)))
    wide = w.math('MAXIMUM', w.math('ADD', w.math('MULTIPLY', grown, 0.74), w.math('MULTIPLY', w.math('SQRT', age), 0.05)), 0.02)
    up = w.math('MULTIPLY', age, 0.026 * rises)
    q = w.vector('SUBTRACT', p, w.out('ShaderNodeCombineXYZ', ((2, up),)))
    far = w.node('ShaderNodeVectorMath', ((0, q),), operation='LENGTH').outputs["Value"]
    unit_ = w.scaled(q, w.math('DIVIDE', 1.0, wide))
    flow = w.vector('ADD', unit_, w.out('ShaderNodeCombineXYZ', ((0, 3.7 + 11.3 * seed), (1, 1.9 * seed), (2, w.math('MULTIPLY', age, -0.10)))))
    bent = w.node('ShaderNodeTexNoise', (("Vector", flow), ("Scale", 1.4), ("Detail", 2.0), ("Roughness", 0.5))).outputs["Color"]
    flow = w.vector('ADD', flow, w.scaled(w.vector('SUBTRACT', bent, (0.5, 0.5, 0.5)), 0.7))

    def bulge(scale, shift):
        """Round lumps with sharp creases between them, as smoke has that rolls up."""
        noise = w.noise(w.vector('ADD', flow, (shift, shift * 0.7, -shift)), scale, 0.0, 0.5)
        return w.math('MINIMUM', w.math('MULTIPLY', w.math('ABSOLUTE', w.math('SUBTRACT', noise, 0.5)), 4.6), 1.0)
    lump = w.math('ADD', w.math('ADD', w.math('MULTIPLY', bulge(1.7, 0.0), 0.50), w.math('MULTIPLY', bulge(3.9, 5.1), 0.27)),
                  w.math('ADD', w.math('MULTIPLY', bulge(8.8, 9.3), 0.15), w.math('MULTIPLY', bulge(19.0, 3.3), 0.08)))
    edge = w.math('ADD', w.math('SUBTRACT', 1.0, w.math('DIVIDE', far, wide)), w.math('MULTIPLY', w.math('SUBTRACT', lump, 0.42), 1.15))
    thin = w.ramp(age, 0.35 * lasts / unit, lasts / unit)  # It gets thinner from its creases on, and is gone at the end.
    body = w.ramp(w.math('SUBTRACT', edge, w.math('MULTIPLY', thin, 0.75)), 0.0, 0.16)
    begun = w.math('GREATER_THAN', age, 0.0)
    left = w.math('MULTIPLY', begun, w.math('SUBTRACT', 1.0, thin))
    density = w.math('MULTIPLY', w.math('MULTIPLY', body, left), dense * (11.0 if hot else 5.0) / size)
    inputs = [("Color", (*color, 1)), ("Density", density), ("Anisotropy", 0.2)]
    if hot:
        heat = w.math('SUBTRACT', w.math('SUBTRACT', 1.62, w.math('MULTIPLY', age, 0.105)), w.math('MULTIPLY', lump, 1.9))
        heat = w.math('MINIMUM', w.math('MAXIMUM', heat, 0.0), 1.25)
        ramp = w.node('ShaderNodeValToRGB', ((0, w.math('DIVIDE', heat, 1.25)),))
        marks = ramp.color_ramp.elements
        marks[0].position, marks[0].color = 0.0, (0.5, 0.012, 0.0, 1)
        marks[1].position, marks[1].color = 1.0, (1.0, 0.74, 0.34, 1)
        for spot, tone in ((0.3, (1.0, 0.12, 0.004, 1)), (0.65, (1.0, 0.38, 0.03, 1))):
            marks.new(spot).color = tone
        glow = w.math('MULTIPLY', w.math('MULTIPLY', w.math('POWER', heat, 2.2), body), w.math('MULTIPLY', begun, 95.0 * bright / size))
        inputs += [("Emission Strength", glow), ("Emission Color", ramp.outputs[0])]
    volume = w.node('ShaderNodeVolumePrincipled', inputs)
    volume.inputs["Density Attribute"].default_value = ""
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(volume.outputs[0], out.inputs["Volume"])
    low, high = -1.45 * size, (1.45 + 0.026 * rises * lasts / unit) * size
    mesh = bpy.data.meshes.new(name)
    corners = [(x, y, z) for z in (low, high) for y in (-1.45 * size, 1.45 * size) for x in (-1.45 * size, 1.45 * size)]
    mesh.from_pydata(corners, [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    mesh.materials.append(material)
    obj = bursts.put(name, mesh, title)
    obj.location = at
    obj.hide_select = True
    obj.display_type = 'BOUNDS'
    _only(obj, first, first + lasts * bursts.rate())
    clear_air([(Vector(at), 1.6 * size, first, first + lasts * bursts.rate())])
    return obj, first + lasts * bursts.rate()


def plume(title, name, at, wide, high, *, color=(0.6, 0.58, 0.56), wind=(0.0, 0.0), first=None, dense=1.0, seed=1):
    """
    Smoke or steam that rises from a place for as long as the film goes, ``wide`` where it comes out and ``high`` where it is
    gone. ``wind`` in metres a second carries it away. With ``first`` it begins at that frame. Returns it, how fast it
    rises, and how far the wind carries it.
    """
    scene = bpy.context.scene
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    speed, start, spread = 0.9 * math.sqrt(high), wide / 2, 0.17
    age = _clock(tree, w, first if first is not None else scene.frame_start - 60 * bursts.rate(), 1.0)
    blown = Vector((wind[0], wind[1])) * (high / speed)
    if blown.length > 2.2 * high:
        blown *= 2.2 * high / blown.length
    place = w.node('ShaderNodeTexCoord').outputs["Object"]
    x, y, z = w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs
    h = w.math('MINIMUM', w.math('MAXIMUM', w.math('DIVIDE', z, high), 0.0), 1.0)
    lean = w.math('POWER', h, 1.35)  # Slowly at first, while it is still hot and fast.
    dx, dy = w.math('SUBTRACT', x, w.math('MULTIPLY', lean, blown.x)), w.math('SUBTRACT', y, w.math('MULTIPLY', lean, blown.y))
    radius = w.math('ADD', start, w.math('MULTIPLY', w.math('MULTIPLY', h, high), spread))
    lumps = 1.15 * (start + 0.5 * high * spread)
    q = w.out('ShaderNodeCombineXYZ', ((0, w.math('ADD', dx, 13.7 * seed)), (1, dy), (2, w.math('SUBTRACT', z, w.math('MULTIPLY', age, speed)))))
    q = w.scaled(q, 1 / lumps)
    turning = w.out('ShaderNodeCombineXYZ', ((0, w.math('MULTIPLY', age, 0.11)), (1, w.math('MULTIPLY', age, -0.07))))  # It rolls as it goes up.
    bent = w.node('ShaderNodeTexNoise', (("Vector", w.vector('ADD', w.scaled(q, 0.55), turning)), ("Scale", 1.0), ("Detail", 1.0))).outputs["Color"]
    bent = w.vector('SUBTRACT', bent, (0.5, 0.5, 0.5))
    bx, by, _bz = w.node('ShaderNodeSeparateXYZ', ((0, bent),)).outputs
    sway = w.math('MULTIPLY', radius, w.math('MULTIPLY', w.ramp(h, 0.0, 0.35), 2.4))
    dx, dy = w.math('ADD', dx, w.math('MULTIPLY', bx, sway)), w.math('ADD', dy, w.math('MULTIPLY', by, sway))
    away = w.math('DIVIDE', w.math('SQRT', w.math('ADD', w.math('MULTIPLY', dx, dx), w.math('MULTIPLY', dy, dy))), radius)
    flow = w.vector('ADD', q, w.scaled(bent, 1.3))
    lump = w.noise(flow, 1.6, 4.0, 0.55)
    loose = w.math('ADD', 0.5, w.math('MULTIPLY', h, 2.6))
    edge = w.math('ADD', w.math('SUBTRACT', 1.0, away), w.math('MULTIPLY', w.math('SUBTRACT', lump, 0.5), loose))
    body = w.ramp(edge, 0.0, 0.75)
    left = w.math('MULTIPLY', w.math('POWER', w.math('SUBTRACT', 1.0, h), 1.3), w.ramp(z, 0.0, 0.25 * start))
    if first is not None:  # The first of it has only come so far.
        left = w.math('MULTIPLY', left, w.ramp(w.math('SUBTRACT', w.math('MULTIPLY', age, speed), z), 0.0, 0.15 * high))
    thinner = w.math('POWER', w.math('DIVIDE', start, radius), 1.45)
    density = w.math('MULTIPLY', w.math('MULTIPLY', body, left), w.math('MULTIPLY', thinner, 2.2 * dense / start))
    volume = w.node('ShaderNodeVolumePrincipled', (("Color", (*color, 1)), ("Density", density), ("Anisotropy", 0.3)))
    volume.inputs["Density Attribute"].default_value = ""
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(volume.outputs[0], out.inputs["Volume"])
    end = 2.3 * (start + high * spread)
    box = [(min(-1.6 * start, b - end), max(1.6 * start, b + end)) for b in blown]
    mesh = bpy.data.meshes.new(name)
    corners = [(i, j, k) for k in (0.0, high) for j in box[1] for i in box[0]]
    mesh.from_pydata(corners, [], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)])
    mesh.materials.append(material)
    obj = bursts.put(name, mesh, title)
    obj.location = at
    obj.hide_select = True
    obj.display_type = 'BOUNDS'
    middle = Vector(at) + Vector((blown.x / 2, blown.y / 2, high / 2))
    clear_air([(middle, 0.5 * math.hypot(high, blown.length) + end, scene.frame_start, scene.frame_end)])
    return obj, speed, blown.length


def _only(obj, first, last):
    """Seen from ``first`` to ``last``, and not before or after."""
    for hidden, frame in ((True, min(bpy.context.scene.frame_start, first) - 1), (False, first), (True, math.ceil(last) + 1)):
        obj.hide_render = obj.hide_viewport = hidden
        obj.keyframe_insert("hide_render", frame=int(frame))
        obj.keyframe_insert("hide_viewport", frame=int(frame))
    for curve in motion.fcurves(obj):
        if curve.data_path.startswith("hide"):
            for point in curve.keyframe_points:
                point.interpolation = 'CONSTANT'


def clear_air(places):
    """
    How finely the fast engine looks at smoke: only as deep as the cameras of the film need it, and with shadows in it.
    ``places`` are middles, radii and the first and last frame of each.
    """
    scene = bpy.context.scene
    settings = scene.eevee
    fog = any(o.get(lighting.AROUND) == "FOG" for o in scene.objects)
    kept = [tuple(row) for row in scene.get("aratasi_smoke", [])] + [(*p[:], r) for p, r, _a, _b in places]
    scene["aratasi_smoke"] = kept
    settings.volumetric_tile_size = '4'
    settings.volumetric_samples = 128
    settings.use_volumetric_shadows = True
    settings.volumetric_shadow_samples = 24
    if fog:
        return
    cameras = [o for o in scene.objects if o.type == 'CAMERA'] or [None]
    near, far = [], []
    keep = scene.frame_current
    for frame in np.linspace(scene.frame_start, scene.frame_end, 5):
        scene.frame_set(int(frame))
        for camera in cameras:
            for x, y, z, r in kept:
                away = (camera.matrix_world.translation - Vector((x, y, z))).length if camera is not None else 6 * r
                near.append(max(away - 1.2 * r, 0.02 * max(r, 0.1)))
                far.append(away + 1.6 * r)
    scene.frame_set(keep)
    settings.use_volume_custom_range = True
    settings.volumetric_start, settings.volumetric_end = max(min(near), 0.01), max(far)
    settings.volumetric_sample_distribution = 0.0 if min(near) > 0.25 * max(far) else 0.8


def flash(title, name, at, size, first, *, color=(1.0, 0.42, 0.13), strength=1.0, curve=None, last=None):
    """A lamp in the middle of it. ``curve`` are pairs of seconds and shares; without it the light of an explosion that dies away."""
    unit = pace(size)
    curve = curve or [(0.0, 0.0), (1 / bursts.rate(), 1.0), (0.7 * unit, 0.75), (2 * unit, 0.34), (5 * unit, 0.12), (9 * unit, 0.0)]
    lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, 'POINT'))
    bpy.context.scene.collection.objects.link(lamp)
    bursts.mark(lamp, title)
    lamp.location = at
    lamp.data.color, lamp.data.shadow_soft_size = color, 0.35 * size
    lamp.data.volume_factor = 0.06  # The smoke shines by its own fire, and would be white with this.
    whole = lamps._power('POINT', 5.0 * strength, 1.6 * size)
    lamp.data["aratasi_base"] = whole
    times = [first + t * bursts.rate() for t, _share in curve]
    frames = np.arange(math.floor(times[0]), math.ceil(times[-1]) + 1)
    breeze._write(lamp.data, "energy", frames, whole * np.interp(frames, times, [s for _t, s in curve]), whole * 1e-3)
    return lamp


def shake(title, first, seconds, degrees, *, at=None, size=None):
    """
    Let the cameras tremble from ``first`` on, less and less. It is laid over whatever movement a camera has. With ``at`` it is as
    strong as an explosion of ``size`` is felt from where the camera is. Returns what it did to which.
    """
    scene, done = bpy.context.scene, []
    rate = bursts.rate()
    for camera in [o for o in scene.objects if o.type == 'CAMERA']:
        much = degrees
        if camera.get("aratasi_footage"):  # It moves as the real one did. The film behind it does not tremble.
            continue
        if at is not None:
            away = max((camera.matrix_world.translation - Vector(at)).length, size)
            much = float(np.clip(degrees * (3.0 * size / away) ** 0.8, 0, 2.2 * degrees))
        much *= min(50.0 / max(camera.data.lens, 1.0), 1.5) ** 0.8  # A long lens shows less, so it may shake less.
        if much < 0.03:
            continue
        path = "rotation_quaternion" if camera.rotation_mode == 'QUATERNION' else "rotation_euler"
        if not any(c.data_path == path for c in motion.fcurves(camera)):
            camera.keyframe_insert(path, frame=scene.frame_start)
        for curve in [c for c in motion.fcurves(camera) if c.data_path == path]:
            noise = curve.modifiers.new('NOISE')
            noise.name = "{:s}: {:s}".format(SHAKES, title)
            noise.scale, noise.phase, noise.depth = 0.095 * rate, 17.0 * curve.array_index + first % 97, 1
            noise.strength = math.radians(much) * (0.5 if path == "rotation_quaternion" else 1) * (0.45 if curve.array_index == 1 else 1) * 2
            noise.use_restricted_range = True
            noise.frame_start, noise.frame_end = first, first + seconds * rate
            noise.blend_in, noise.blend_out = 0, 0.9 * seconds * rate
        done.append((camera, much))
    return done


def still(title):
    """Take the trembling of an effect away again."""
    for camera in [o for o in bpy.context.scene.objects if o.type == 'CAMERA']:
        for curve in motion.fcurves(camera):
            for modifier in [m for m in curve.modifiers if m.type == 'NOISE' and m.name == "{:s}: {:s}".format(SHAKES, title)]:
                curve.modifiers.remove(modifier)
