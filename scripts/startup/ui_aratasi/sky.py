# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The sky over a scene outdoors: sun or moon where they are said to be, clouds that drift, stars, and fog on the ground.
"""

import math

import bpy
from mathutils import Matrix, Vector

from . import lighting, motion, weave

TAG = "aratasi_sky"

# Straight up, at the horizon, around the sun; colour, strength and height of the sun; how much light the sky gives; clouds; softness of the sun.
PRESETS = {
    'DAY': ((0.075, 0.2, 0.55), (0.5, 0.66, 0.85), (1.0, 0.93, 0.8), (1.0, 0.93, 0.83), 5.5, 48, 0.85, 0.35, 0.6),
    'MORNING': ((0.13, 0.27, 0.55), (0.9, 0.72, 0.55), (1.0, 0.72, 0.42), (1.0, 0.76, 0.5), 5.0, 14, 0.7, 0.3, 0.8),
    'SUNSET': ((0.07, 0.1, 0.3), (0.95, 0.36, 0.12), (1.0, 0.42, 0.1), (1.0, 0.45, 0.17), 4.0, 5, 0.6, 0.45, 1.0),
    'NIGHT': ((0.004, 0.009, 0.028), (0.02, 0.035, 0.075), (0.05, 0.07, 0.1), (0.55, 0.72, 1.0), 0.9, 38, 1.0, 0.15, 0.6),
    'OVERCAST': ((0.42, 0.46, 0.52), (0.62, 0.65, 0.68), (0.7, 0.7, 0.7), (0.95, 0.97, 1.0), 0.7, 55, 1.0, 1.0, 25.0)}
WORDS = {'DAY': "Clear day", 'MORNING': "Morning", 'SUNSET': "Sunset", 'NIGHT': "Night", 'OVERCAST': "Overcast"}


def clear(scene):
    """Take our sky away, so that other light can be set up. A sky of the person's own stays."""
    for obj in [o for o in scene.objects if o.get(lighting.AROUND) == "FOG"]:
        mesh = obj.data
        bpy.data.objects.remove(obj)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    if scene.world is not None and TAG in scene.world:
        old, scene.world = scene.world, None
        if not old.users:
            bpy.data.worlds.remove(old)
    tint(scene)


def hazy(material, w):
    """Let a material fade into the colour of the sky with distance, as land does. ``tint`` says into which."""
    end = next(n for n in material.node_tree.nodes if n.type == 'OUTPUT_MATERIAL')
    surface = end.inputs["Surface"].links[0].from_socket
    color = w.node('ShaderNodeRGB')
    reach = w.node('ShaderNodeValue')
    color.name, reach.name = "Haze color", "Haze reach"
    reach.outputs[0].default_value = 1e9
    far = w.math('SUBTRACT', 1.0, w.math('EXPONENT', w.math('DIVIDE', w.node('ShaderNodeCameraData').outputs["View Distance"], w.math('MULTIPLY', reach.outputs[0], -1.0))))
    share = w.math('MULTIPLY', far, w.node('ShaderNodeLightPath').outputs["Is Camera Ray"])
    air = w.node('ShaderNodeEmission', (("Color", color.outputs[0]),))
    both = w.node('ShaderNodeMixShader', ((0, share), (1, surface), (2, air.outputs[0])))
    w.tree.links.new(both.outputs[0], end.inputs["Surface"])


def tint(scene):
    """Give the land the haze of the sky that is over it now, or none."""
    preset = scene.world.get(TAG) if scene.world is not None else None
    land = [o for o in scene.objects if o.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"}]
    wide = lighting.far_off(scene)
    for made in {m for o in land for m in o.data.materials if m is not None}:
        color, reach = (made.node_tree.nodes.get(name) for name in ("Haze color", "Haze reach"))
        if color is None or reach is None:
            continue
        reach.outputs[0].default_value = 1e9
        if preset in PRESETS:
            edge, ambient = PRESETS[preset][1], PRESETS[preset][6]
            color.outputs[0].default_value = (*(c * ambient for c in edge), 1.0)
            reach.outputs[0].default_value = max(wide, 100) * {'OVERCAST': 0.35}.get(preset, 0.75)


def _toward(height, turn):
    """The way to the sun: ``height`` over the horizon, ``turn`` from -Y, the front, towards +X, both in degrees."""
    h, t = math.radians(height), math.radians(turn)
    return Vector((math.sin(t) * math.cos(h), -math.cos(t) * math.cos(h), math.sin(h)))


def _world(preset, way, clouds, night, drift):
    top, edge, near, _color, _power, _height, ambient, _clouds, _soft = PRESETS[preset]
    world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    world[TAG] = preset
    tree = world.node_tree
    tree.nodes.clear()
    w = weave.Weave(tree)
    look = w.vector('NORMALIZE', w.node('ShaderNodeTexCoord').outputs["Generated"])
    up = w.node('ShaderNodeSeparateXYZ', ((0, look),)).outputs[2]
    high = w.math('POWER', w.math('MAXIMUM', up, 0.0), 0.5)
    color = w.mix(high, edge, top)
    to_sun = w.node('ShaderNodeVectorMath', ((0, look), (1, tuple(way))), operation='DOT_PRODUCT').outputs["Value"]
    facing = w.math('MAXIMUM', to_sun, 0.0)
    if preset != 'OVERCAST':
        glow = w.math('ADD', w.math('MULTIPLY', w.math('POWER', facing, 9.0), 0.4), w.math('MULTIPLY', w.math('POWER', facing, 160.0), 0.6))
        color = w.mix(glow, color, near)
    seen = w.node('ShaderNodeLightPath').outputs["Is Camera Ray"]
    if night:
        stars = w.node('ShaderNodeTexVoronoi', (("Vector", look), ("Scale", 130.0)))
        size = w.node('ShaderNodeSeparateColor', ((0, stars.outputs["Color"]),))
        reach = w.math('ADD', 0.02, w.math('MULTIPLY', w.math('POWER', size.outputs[0], 6.0), 0.11))
        star = w.math('MULTIPLY', w.math('LESS_THAN', stars.outputs["Distance"], reach), w.math('POWER', size.outputs[1], 2.0))
        star = w.math('MULTIPLY', w.math('MULTIPLY', star, seen), w.ramp(up, 0.0, 0.25))
        color = w.mix(star, color, (0.9, 0.93, 1.0))
    if preset != 'OVERCAST':  # The disc itself is only seen: its light comes from the lamp.
        across = math.cos(math.radians(0.7 if night else 0.55))
        disc = w.math('MULTIPLY', w.math('GREATER_THAN', to_sun, across), seen)
        bright = (0.8, 0.85, 0.9) if night else tuple(12 * c for c in near)
        color = w.mix(disc, color, bright)
    if clouds > 0:
        # A flat layer high up, seen from below: far away it is squeezed together at the horizon.
        flat = w.scaled(look, w.math('DIVIDE', 1.0, w.math('ADD', w.math('MAXIMUM', up, 0.0), 0.09)))
        place = w.vector('ADD', w.vector('MULTIPLY', flat, (1, 1, 0)), (3.7, 1.9, 0.0))
        if drift:
            moving = w.node('ShaderNodeCombineXYZ')
            curve = moving.inputs[0].driver_add("default_value")
            curve.driver.expression = "frame * {:.6f}".format(drift)
            place = w.vector('ADD', place, moving.outputs[0])
        form = w.noise(place, 0.85, 9.0, 0.56)
        beside = w.noise(w.vector('ADD', place, (way.x * 0.12, way.y * 0.12, 0)), 0.85, 4.0, 0.56)
        begin = 0.66 - 0.4 * clouds
        cover = w.math('MULTIPLY', w.ramp(form, begin, begin + 0.16), w.ramp(up, 0.0, 0.12) if clouds < 0.95 else 1.0)
        # Thin where there is less of it, and darker on the side away from the sun.
        shade = w.math('ADD', 0.5, w.math('MULTIPLY', w.math('SUBTRACT', form, beside), 3.5), None)
        shade = w.math('SUBTRACT', shade, w.math('MULTIPLY', w.ramp(form, begin + 0.1, begin + 0.5), 0.35))
        dark, light = {'DAY': ((0.5, 0.55, 0.63), (1.0, 0.99, 0.96)), 'MORNING': ((0.5, 0.44, 0.47), (1.0, 0.84, 0.68)), 'SUNSET': ((0.22, 0.12, 0.17), (1.0, 0.42, 0.18)),
                       'NIGHT': ((0.003, 0.004, 0.008), (0.014, 0.018, 0.028)), 'OVERCAST': ((0.36, 0.39, 0.43), (0.78, 0.8, 0.82))}[preset]
        color = w.mix(cover, color, w.mix(w.ramp(shade, 0.1, 0.9), dark, light))
    # Under the horizon lies haze, for where the land ends.
    color = w.mix(w.ramp(up, -0.02, -0.25), color, tuple(0.45 * c for c in edge))
    background = w.node('ShaderNodeBackground', (("Color", color), ("Strength", ambient)))
    end = tree.nodes.new('ShaderNodeOutputWorld')
    tree.links.new(background.outputs[0], end.inputs["Surface"])
    world.color = edge
    return world


def _fog(scene, thick, color):
    """Fog that lies over the ground up to a height, thick enough that things at the edge of sight fade."""
    land = [o for o in scene.objects if o.get(lighting.AROUND) == "LAND"]
    center, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
    if land:
        low, high = motion._bounds(land[0])
        wide, floor, top = 1.6 * max(high.x - low.x, high.y - low.y), low.z, high.z
        middle = (low + high) / 2
        top = min(top, center.z + 3 * radius) if radius > 1.5 else top
    else:
        wide, floor, top, middle = 60 * radius, center.z - radius, center.z + radius, center
    tall = max(top - floor, 0.06 * wide) * 1.3
    made = bpy.data.materials.new("Fog")
    made.use_nodes = True
    tree = made.node_tree
    tree.nodes.clear()
    w = weave.Weave(tree)
    height = w.node('ShaderNodeSeparateXYZ', ((0, w.node('ShaderNodeNewGeometry').outputs["Position"]),)).outputs[2]
    # At full strength one sees about a fifth of the way across.
    dense = 9.0 * thick ** 1.5 / wide
    density = w.math('MULTIPLY', w.ramp(height, floor + tall, floor + 0.15 * tall), dense)
    volume = w.node('ShaderNodeVolumePrincipled', (("Color", color), ("Density", density), ("Anisotropy", 0.35)))
    end = tree.nodes.new('ShaderNodeOutputMaterial')
    tree.links.new(volume.outputs[0], end.inputs["Volume"])
    # Air and not a box with sides: nobody can stand on it, and a click goes through it.
    group = bpy.data.node_groups.new("Fog", 'GeometryNodeTree')
    group.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    air = weave.Weave(group)
    box = air.out('GeometryNodeVolumeCube', (("Density", 1.0), ("Min", (-wide / 2, -wide / 2, 0.0)), ("Max", (wide / 2, wide / 2, tall)),
                                             ("Resolution X", 8), ("Resolution Y", 8), ("Resolution Z", 8)))
    air.node('NodeGroupOutput', ((0, air.out('GeometryNodeSetMaterial', (("Geometry", box), ("Material", made)))),))
    obj = bpy.data.objects.new("Fog", bpy.data.meshes.new("Fog"))
    obj.location = (middle.x, middle.y, floor - 0.02 * tall)
    obj.modifiers.new("Fog", 'NODES').node_group = group
    obj.hide_select = True
    lighting.surround(scene, obj, "FOG")
    settings = scene.eevee
    settings.volumetric_start, settings.volumetric_end = 0.1, max(1.2 * wide, 100.0)
    return obj


def make(context, preset, *, height=None, turn=None, clouds=None, fog=0.0, drift=0.0):
    """Put a sky over the scene. ``height`` and ``turn`` say where the sun is, in degrees. Returns what was made, in words."""
    scene = context.scene
    _top, edge, _near, color, power, usual, _ambient, cloudy, soft = PRESETS[preset]
    height = usual if height is None else min(max(height, 0.5), 90)
    turn = 40.0 if turn is None else turn
    clouds = cloudy if clouds is None else min(max(clouds, 0.0), 1.0)
    clear(scene)
    lighting._remove_our_lights(scene)
    way = _toward(height, turn)
    scene.world = _world(preset, way, clouds, preset == 'NIGHT', drift)
    center, radius = lighting.scene_bounds(scene, context.view_layer)
    name = "Moon" if preset == 'NIGHT' else "Sun"
    if preset not in {'OVERCAST'}:
        power *= 1 - 0.55 * max(clouds - 0.5, 0) * 2
    sun = lighting._add_light(scene, name, 'SUN', power, color, center + way * max(radius, 1) * 3, center, math.radians(soft) / 4)
    sun.matrix_world = Matrix.Translation(sun.location) @ way.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    if fog > 0:
        _fog(scene, min(fog, 1.0), (*(0.3 + 0.7 * c for c in edge), 1.0) if preset != 'NIGHT' else (0.35, 0.42, 0.55, 1.0))
    tint(scene)
    settings = getattr(scene, "aratasi", None)
    if settings is not None:
        lighting.adjust(scene, settings.brightness, settings.softness)
    return "{:s} sky, the {:s} {:.3g} degrees high{:s}{:s}".format(
        WORDS[preset], name.lower(), height, ", clouds over {:.0f} % of it".format(100 * clouds) if clouds else ", no clouds", ", with fog" if fog else "")
