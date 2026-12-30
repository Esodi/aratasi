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


def from_picture(scene, path, name, *, turn=0.0, strength=1.0, seen=True):
    """Light a scene by a photograph of everything around a place. ``turn`` is in degrees; without ``seen`` the background stays plain."""
    clear(scene)
    world = bpy.data.worlds.new(name)
    world.use_nodes = True
    world[TAG] = "PICTURE"
    tree = world.node_tree
    end = next(n for n in tree.nodes if n.type == 'OUTPUT_WORLD')
    light = next(n for n in tree.nodes if n.type == 'BACKGROUND')
    place, way, picture = (tree.nodes.new(kind) for kind in ('ShaderNodeTexCoord', 'ShaderNodeMapping', 'ShaderNodeTexEnvironment'))
    picture.image = bpy.data.images.load(path, check_existing=True)
    way.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(turn))
    tree.links.new(place.outputs["Generated"], way.inputs["Vector"])
    tree.links.new(way.outputs["Vector"], picture.inputs["Vector"])
    tree.links.new(picture.outputs["Color"], light.inputs["Color"])
    light.inputs["Strength"].default_value = strength
    if not seen:
        plain, ray, both = (tree.nodes.new(kind) for kind in ('ShaderNodeBackground', 'ShaderNodeLightPath', 'ShaderNodeMixShader'))
        plain.inputs["Color"].default_value = (0.62, 0.62, 0.62, 1.0)
        tree.links.new(ray.outputs["Is Camera Ray"], both.inputs[0])
        tree.links.new(light.outputs[0], both.inputs[1])
        tree.links.new(plain.outputs[0], both.inputs[2])
        tree.links.new(both.outputs[0], end.inputs["Surface"])
    for index, node in enumerate((place, way, picture)):
        node.location = (-900 + 220 * index, 0)
    if world.users and scene.world is not None and not scene.world.users:
        bpy.data.worlds.remove(scene.world)
    scene.world = world
    tint(scene)
    return world


def _toward(height, turn):
    """The way to the sun: ``height`` over the horizon, ``turn`` from -Y, the front, towards +X, both in degrees."""
    h, t = math.radians(height), math.radians(turn)
    return Vector((math.sin(t) * math.cos(h), -math.cos(t) * math.cos(h), math.sin(h)))


# The dark and the light side of clouds.
_CLOUDS = {'DAY': ((0.5, 0.55, 0.63), (1.0, 0.99, 0.96)), 'MORNING': ((0.5, 0.44, 0.47), (1.0, 0.84, 0.68)), 'SUNSET': ((0.22, 0.12, 0.17), (1.0, 0.42, 0.18)),
           'NIGHT': ((0.003, 0.004, 0.008), (0.014, 0.018, 0.028)), 'OVERCAST': ((0.36, 0.39, 0.43), (0.78, 0.8, 0.82))}


def _world(preset, way, clouds, night, drift, between=None):
    """
    ``between`` is for a day that passes: how the sky is at one moment of it, as (top, edge, near the sun, ambient, dark side of
    clouds, their light side, share of the stars). The nodes are the same at every moment, only their values differ.
    """
    top, edge, near, _color, _power, _height, ambient, _clouds, _soft = PRESETS[preset]
    dark, light = _CLOUDS[preset]
    if between is not None:
        top, edge, near, ambient, dark, light, night = between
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
    if night or between is not None:
        stars = w.node('ShaderNodeTexVoronoi', (("Vector", look), ("Scale", 130.0)))
        size = w.node('ShaderNodeSeparateColor', ((0, stars.outputs["Color"]),))
        reach = w.math('ADD', 0.02, w.math('MULTIPLY', w.math('POWER', size.outputs[0], 6.0), 0.11))
        star = w.math('MULTIPLY', w.math('LESS_THAN', stars.outputs["Distance"], reach), w.math('POWER', size.outputs[1], 2.0))
        star = w.math('MULTIPLY', w.math('MULTIPLY', star, seen), w.ramp(up, 0.0, 0.25))
        if between is not None:
            star = w.math('MULTIPLY', star, night)
        color = w.mix(star, color, (0.9, 0.93, 1.0))
    if preset != 'OVERCAST':  # The disc itself is only seen: its light comes from the lamp.
        moon = night and between is None
        across = math.cos(math.radians(0.7 if moon else 0.55))
        disc = w.math('MULTIPLY', w.math('GREATER_THAN', to_sun, across), seen)
        bright = (0.8, 0.85, 0.9) if moon else tuple(12 * c for c in near)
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


# -----------------------------------------------------------------------------
# A day that passes

def _at_hour(hour):
    """Where the sun is at an hour: how high, and from where. It rises at 6 in the east (+X) and sets at 18, highest at 12 in front."""
    return 62.0 * math.sin(math.pi * (hour - 6) / 12), 90.0 - (hour - 6) * 15.0


def _moment(hour):
    """How the sky is at an hour, between the presets. Also color and power of the sun, and power of the moon."""
    high, _turn = _at_hour(hour)
    low = 'MORNING' if hour % 24 < 12 else 'SUNSET'
    marks = [(-90.0, 'NIGHT'), (-9.0, 'NIGHT'), (3.0, low), (12.0, low), (34.0, 'DAY'), (91.0, 'DAY')]
    (a, one), (b, other) = next(pair for pair in zip(marks, marks[1:]) if pair[0][0] <= high <= pair[1][0])
    share = (high - a) / (b - a)

    def mix(p, q):
        return tuple(x + (y - x) * share for x, y in zip(p, q))
    first, second = PRESETS[one], PRESETS[other]
    top, edge, near, color = (mix(first[i], second[i]) for i in range(4))
    ambient = first[6] + (second[6] - first[6]) * share
    dark, light = (mix(_CLOUDS[one][i], _CLOUDS[other][i]) for i in range(2))
    stars = min(max((-high - 1.0) / 7.0, 0.0), 1.0)
    rises = min(max((high + 1.5) / 18.0, 0.0), 1.0)
    sun = PRESETS['DAY'][4] * rises * rises * (3 - 2 * rises)
    color = PRESETS[low][3] if high <= 3 else color
    return (top, edge, near, ambient, dark, light, stars), color, sun, PRESETS['NIGHT'][4] * stars


def pass_day(context, first, last, from_hour, to_hour):
    """Let the sun go over the sky from one hour to another, with dusk, stars and moon. Returns what happens, in words."""
    from .assistant.base import ToolError
    if not 0 <= from_hour <= 24 or not from_hour < to_hour <= from_hour + 48:
        raise ToolError("from_hour is from 0 to 24, and to_hour comes after it; the next morning at 7 is 31")
    scene = context.scene
    clear(scene)
    lighting._remove_our_lights(scene)
    center, radius = lighting.scene_bounds(scene, context.view_layer)
    reach = max(radius, 1) * 3
    sun = lighting._add_light(scene, "Sun", 'SUN', 1.0, (1, 1, 1), center, center + Vector((0, 0, -1)), math.radians(0.6) / 4)
    moon = lighting._add_light(scene, "Moon", 'SUN', 0.0, PRESETS['NIGHT'][3], center, center + Vector((0, 0, -1)), math.radians(0.6) / 4)
    from_moon = _toward(38, -30)
    moon.location, moon.rotation_euler = center + from_moon * reach, from_moon.to_track_quat('Z', 'Y').to_euler()
    count = min(max(int((to_hour - from_hour) * 4), 8), 96)
    keep, before, world, tints = scene.frame_current, None, None, []
    haze = [m.node_tree.nodes["Haze color"] for m in {m for o in scene.objects if o.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"} for m in o.data.materials if m is not None}
            if m.node_tree is not None and "Haze color" in m.node_tree.nodes]
    for i in range(count + 1):
        hour = from_hour + (to_hour - from_hour) * i / count
        frame = first + (last - first) * i / count
        between, color, power, night = _moment(hour)
        way = _toward(*_at_hour(hour))
        now = _world('DAY', way, 0.35, False, 0.0, between)
        if world is None:
            world = now
            scene.world = world
        pairs = [(mine, other) for mine, other in zip(world.node_tree.nodes, now.node_tree.nodes)]
        for mine, other in pairs:
            for j, (socket, new) in enumerate(zip(mine.inputs, other.inputs)):
                if socket.is_linked or not hasattr(new, "default_value") or isinstance(new.default_value, str):
                    continue
                value = new.default_value
                tints.append((mine.name, j, frame, tuple(value) if hasattr(value, "__len__") else value))
        if now != world:
            bpy.data.worlds.remove(now)
        turned = way.to_track_quat('Z', 'Y')
        before = turned.to_euler('XYZ', before) if before is not None else turned.to_euler('XYZ')
        sun.rotation_euler, sun.location = before, center + way * reach
        sun.data.energy, sun.data.color, moon.data.energy = power, color, night
        for owner, path in ((sun, "rotation_euler"), (sun, "location"), (sun.data, "energy"), (sun.data, "color"), (moon.data, "energy")):
            owner.keyframe_insert(path, frame=frame)
        for node in haze:
            node.outputs[0].default_value = (*(c * between[3] for c in between[1]), 1.0)
            node.outputs[0].keyframe_insert("default_value", frame=frame)
    # Only what differs in the course of the day is saved.
    ways = {}
    for name, j, frame, value in tints:
        ways.setdefault((name, j), []).append((frame, value))
    for (name, j), rows in ways.items():
        if any(value != rows[0][1] for _frame, value in rows):
            socket = world.node_tree.nodes[name].inputs[j]
            for frame, value in rows:
                socket.default_value = value
                socket.keyframe_insert("default_value", frame=frame)
    reachable = max(lighting.far_off(scene), 100) * 0.75
    for node in haze:
        beside = node.id_data.nodes.get("Haze reach")
        if beside is not None:
            beside.outputs[0].default_value = reachable
    scene.frame_set(keep)
    marks = [("the sun rises", 6), ("noon", 12), ("the sun sets", 18), ("midnight", 24), ("the sun rises again", 30)]
    told = ["{:s} at frame {:d}".format(word, round(first + (last - first) * (h - from_hour) / (to_hour - from_hour))) for word, h in marks if from_hour < h < to_hour]
    return "a day passes from {:g} to {:g} o'clock, from frame {:d} to {:d}{:s}. The sun comes from the right (+X), stands in front (-Y) at noon and goes down on the left; shadows turn with it, and stars and a moon come with the dark".format(
        from_hour, to_hour % 24 if to_hour != 24 else 24, first, last, ": " + ", ".join(told) if told else "")
