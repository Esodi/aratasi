# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The photographer's paper: a floor for something that stands alone.

A single thing with nothing under it floats in grey, and no light makes that look like a photograph. So it gets a sheet of paper, on which its
shadow falls, and which goes over into a background of the same brightness without an edge. That works from every side, also for a camera
that goes round it. It is laid by the ready lights and taken away as soon as there is a ground, a room or a sky.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import lighting, materials

TAG = "STUDIO"
_REACH, _FADES, _MEETS = 4.2, 1.2, 2.5  # In sizes of the thing: how far the paper goes, from where on it fades, and where it is as bright as what is behind it.
_SHIELD = "Not on the paper"
_FARTHEST = 15.0  # Metres that somebody on it may walk to each side of the middle.
_ABOVE = 0.62  # How bright the background is high up, next to its brightness at the floor.
_LARGEST = 4.0  # Metres from the middle: a photographer's studio holds a car, but no house.
_ROOM = 1.5  # From this size on, what has walls around its middle is a room, and no longer a cupboard.
_TONES = {'SOFT': "#B9B6B0", 'WINDOW': "#BDB7AB", 'EVENING': "#8F857D", 'PORTRAIT': "#8E9196", 'DRAMATIC': "#26282C", 'SCARY': "#1B1F21", 'NEON': "#1A1822", 'STAGE': "#1D1D20",
          'CANDLELIGHT': "#33281F", 'MOONLIGHT': "#454C5C", 'BRIGHT': "#EDEDEC"}


def of(scene):
    return next((o for o in scene.objects if o.get(lighting.AROUND) == TAG), None)


def clear(scene):
    """Take the paper away. Returns whether there was any."""
    sheet = of(scene)
    if sheet is None:
        return False
    for lamp in scene.objects:
        if lamp.type == 'LIGHT' and lamp.light_linking.receiver_collection is not None and lamp.light_linking.receiver_collection.name.startswith(_SHIELD):
            lamp.light_linking.receiver_collection = None
    for group in [c for c in bpy.data.collections if c.name.startswith(_SHIELD) and sheet.name in c.objects]:
        bpy.data.collections.remove(group)
    mesh = sheet.data
    bpy.data.objects.remove(sheet)
    if not mesh.users:
        for material in list(mesh.materials):
            if material is not None and material.users == 1:
                bpy.data.materials.remove(material)
        bpy.data.meshes.remove(mesh)
    if scene.world is not None and scene.world.node_tree is not None:
        for node in [n for n in scene.world.node_tree.nodes if n.name.startswith(lighting.BACKDROP)]:
            scene.world.node_tree.nodes.remove(node)
    return True


def alone(scene):
    """Whether what the scene is about stands with nothing under and around it, and is of a size that fits into a studio."""
    view_layer = bpy.context.view_layer
    if not lighting._subjects(scene, view_layer):
        return False
    sheet = of(scene)
    if any((lighting.FLOOR_TAG in o or o.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"}) and o != sheet for o in scene.objects):
        return False
    middle, radius = lighting.scene_bounds(scene, view_layer)
    if radius > _LARGEST:
        return False
    hidden = sheet is not None and not sheet.hide_get()
    if hidden:
        sheet.hide_set(True)
    try:
        view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        under = around = 0
        for i in range(8):
            way = Vector((math.cos(math.tau * i / 8), math.sin(math.tau * i / 8), 0))
            under += scene.ray_cast(depsgraph, middle + way * radius * 1.15 + Vector((0, 0, radius)), (0, 0, -1), distance=radius * 2.5)[0]
            if radius > _ROOM:  # A wall is seen from its front from within a room, but not from the middle of something solid.
                hit, place, normal, *_rest = scene.ray_cast(depsgraph, middle + Vector((0, 0, radius * 0.1)), way)
                around += hit and (place - middle).length > radius * 0.4 and normal.dot(way) < 0
        return under <= 2 and around < 5
    finally:
        if hidden:
            sheet.hide_set(False)


def _shield(scene, sheet, middle, low, reach):
    """
    Keep small lamps off the paper, as photographers do with black boards: a low lamp shines on the thing, but on the paper it makes a bright
    patch in front of it, and a straight line where its light ends. The strongest lamp stays, for the shadow.
    """
    lamps = [o for o in scene.objects if o.type == 'LIGHT' and not o.hide_render]
    spots = [(middle.x, middle.y, low)]
    main = max(lamps, key=lambda lamp: float(_bright([lamp], spots).sum()), default=None)
    shielded = None
    for lamp in lamps:
        if lamp == main or lamp.data.type != 'AREA' or lamp.light_linking.receiver_collection is not None:
            continue
        shines = -(lamp.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        at = lamp.matrix_world.translation
        if shines.xy.length < 1e-3 or (shines.xy.dot((middle - at).xy) - shines.z * (at.z - low)) / shines.xy.length > reach:
            continue
        if shielded is None:
            shielded = bpy.data.collections.new(_SHIELD)
            shielded.objects.link(sheet)
            shielded.collection_objects[0].light_linking.link_state = 'EXCLUDE'
        lamp.light_linking.receiver_collection = shielded


def _bright(lamps, places):
    """The light that comes from the lamps to flat places on the floor, watts a square metre."""
    total = np.zeros((len(places), 3))
    for lamp in lamps:
        group = lamp.light_linking.receiver_collection if lamp.type == 'LIGHT' else None
        if lamp.type != 'LIGHT' or lamp.hide_render or group is not None and group.name.startswith(_SHIELD):
            continue
        data, at, color = lamp.data, lamp.matrix_world.translation, np.array(lamp.data.color)
        shines = -(lamp.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        for i, place in enumerate(places):
            if data.type == 'SUN':
                total[i] += color * data.energy * max(-shines.z, 0)
                continue
            way = Vector(place) - at
            far = max(way.length, 1e-3)
            way /= far
            falls = max(-way.z, 0) / (far * far)
            if data.type == 'AREA':
                total[i] += color * data.energy / math.pi * max(way.dot(shines), 0) * falls
            elif data.type == 'POINT' or way.dot(shines) > math.cos(data.spot_size / 2):
                total[i] += color * data.energy / (4 * math.pi ** 2) * falls
    return total


def _place(scene):
    """The middle of the paper, how large the thing on it is, how far it goes to each side, and the height of the floor."""
    from . import acting, skeleton
    from .. import motion
    view_layer = bpy.context.view_layer
    things = lighting._subjects(scene, view_layer)
    middle, radius = lighting.scene_bounds(scene, view_layer)
    low = min((motion._bounds(o)[0].z for o in things), default=0.0)
    spots = [middle.xy]
    for root in {skeleton.mover(o) or o for o in things}:
        bag = acting._bag(root)
        if bag is None:
            continue
        moved, turn = "location", None
        if root.type == 'ARMATURE' and skeleton.core(root) in root.data.bones:
            bone = next((b for b in root.data.bones if b.parent is None and bag.fcurves.find(acting._path(b.name, "location"))), root.data.bones[skeleton.core(root)])
            moved, turn = acting._path(bone.name, "location"), root.matrix_world.to_3x3() @ bone.matrix_local.to_3x3()
        curves = [bag.fcurves.find(moved, index=i) for i in range(3)]
        if not any(curves):
            continue
        at = lambda frame: Vector([curve.evaluate(frame) if curve else 0.0 for curve in curves])
        here = at(scene.frame_current)
        for frame in np.linspace(scene.frame_start, scene.frame_end, 24):
            gone = at(frame) - here
            spots.append(middle.xy + (turn @ gone if turn is not None else gone).xy)
    lows, highs = ([side(p[i] for p in spots) for i in (0, 1)] for side in (min, max))
    center = Vector(((lows[0] + highs[0]) / 2, (lows[1] + highs[1]) / 2, middle.z))
    return center, radius, min(max((p - center.xy).length for p in spots), _FARTHEST), low


def keep(scene):
    """After a change: the paper goes when there is a ground or a room now, and comes along when the thing on it has another size or place."""
    sheet = of(scene)
    if sheet is None:
        return
    middle, radius, away, low = _place(scene)
    kept = list(sheet["aratasi_paper"])
    if max(abs(a - b) for a, b in zip(kept, (*middle.xy, radius, low, away))) < 0.02 * radius and len([o for o in scene.objects if lighting.FLOOR_TAG in o]) == 1:
        if alone(scene):
            return
    preset, color = sheet["aratasi_light_of"], sheet["aratasi_paper_color"]
    if not alone(scene):
        clear(scene)
    else:
        lay(scene, preset, color or None)


def lay(scene, preset, wanted=None):
    """
    Put paper under what stands alone, in ``wanted`` as #RRGGBB or in what suits the light. Returns a few words about it, or an empty text.
    Called when the lamps are set, because the background is made as bright as the paper is where it ends.
    """
    clear(scene)
    if str(wanted or "").upper() == "NONE" or preset not in _TONES or not alone(scene):
        return ""
    color = materials.hex_color(wanted or _TONES[preset])[:3]
    view_layer = bpy.context.view_layer
    middle, radius, away, low = _place(scene)
    reach, count = away + radius * _REACH, 96
    mesh = bpy.data.meshes.new("Studio paper")
    mesh.from_pydata([(reach * math.cos(math.tau * i / count), reach * math.sin(math.tau * i / count), 0) for i in range(count)], [], [range(count)])
    material = bpy.data.materials.new("Studio paper")
    material.use_nodes = True
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (*color, 1.0), 0.62
    shader.inputs["Specular IOR Level"].default_value = 0.25
    place, far, fade = (tree.nodes.new("ShaderNode" + kind) for kind in ("TexCoord", "VectorMath", "MapRange"))
    far.operation, fade.interpolation_type = 'LENGTH', 'SMOOTHERSTEP'
    for name, value in (("From Min", away + radius * _FADES), ("From Max", reach * 0.98), ("To Min", 1.0), ("To Max", 0.0)):
        fade.inputs[name].default_value = value
    tree.links.new(place.outputs["Object"], far.inputs[0])
    tree.links.new(far.outputs["Value"], fade.inputs["Value"])
    tree.links.new(fade.outputs[0], shader.inputs["Alpha"])
    mesh.materials.append(material)
    sheet = bpy.data.objects.new("Studio paper", mesh)
    sheet.location = (middle.x, middle.y, low - radius * 4e-4)
    sheet[lighting.FLOOR_TAG], sheet["aratasi_backdrop"] = True, True
    sheet["aratasi_paper"], sheet["aratasi_light_of"], sheet["aratasi_paper_color"] = (middle.x, middle.y, radius, low, away), preset, wanted or ""
    scene.collection.objects.link(sheet)
    lighting.surround(scene, sheet, TAG)
    sheet.hide_select = True
    view_layer.update()
    _shield(scene, sheet, middle, low, reach)
    # What is seen beyond it: the paper as it is lit further away, not as black as a real studio would be there.
    world, background = lighting._ensure_world(scene)
    glow = np.array(background.inputs["Color"].default_value[:3]) * background.inputs["Strength"].default_value
    # Taken where the paper has nearly gone: were it brighter than that, a dark band would lie between the two.
    round_ = np.linspace(0, math.tau, 16, endpoint=False)
    here = _bright(scene.objects, [(middle.x + (away + radius * _MEETS) * math.cos(a), middle.y + (away + radius * _MEETS) * math.sin(a), low) for a in round_]) / math.pi + glow
    seen = np.array(color) * here.mean(axis=0)
    # The lamps stand on one side, so it is not equally bright all round.
    grey = here.mean(axis=1) / max(here.mean(), 1e-9) - 1
    uneven = Vector((2 * float((grey * np.cos(round_)).mean()), 2 * float((grey * np.sin(round_)).mean()), 0))
    uneven *= min(1, 0.7 / max(uneven.length, 1e-6))
    nodes, links = world.node_tree.nodes, world.node_tree.links
    ray, mix = nodes.new("ShaderNodeLightPath"), nodes.new("ShaderNodeMix")
    ray.name, mix.name, mix.data_type = lighting.BACKDROP, lighting.BACKDROP + " color", 'RGBA'
    strength = max(background.inputs["Strength"].default_value, 1e-4)
    mix.clamp_result = False
    mix.inputs[6].default_value = background.inputs["Color"].default_value
    mix.inputs[7].default_value = (*[float(v) / strength for v in seen], 1.0)
    links.new(ray.outputs["Is Camera Ray"], mix.inputs[0])

    def node(kind, name, **more):
        made = nodes.new("ShaderNode" + kind)
        made.name = lighting.BACKDROP + " " + name
        for key, value in more.items():
            setattr(made, key, value)
        return made
    # Like the bent paper of a studio: bright where it leaves the floor, darker further up, and brighter on the side where the lamps shine.
    way, flat, level = node("TexCoord", "way"), node("VectorMath", "flat", operation='MULTIPLY'), node("VectorMath", "level", operation='NORMALIZE')
    side, parts, rises = node("VectorMath", "side", operation='DOT_PRODUCT'), node("SeparateXYZ", "parts"), node("MapRange", "rises", interpolation_type='SMOOTHERSTEP')
    add, much, times = node("Math", "add"), node("Math", "much", operation='MULTIPLY'), node("VectorMath", "times", operation='SCALE')
    flat.inputs[1].default_value, side.inputs[1].default_value, add.inputs[1].default_value = (1, 1, 0), uneven, 1.0
    for name, value in (("From Min", -0.02), ("From Max", 0.45), ("To Min", 1.0), ("To Max", _ABOVE)):
        rises.inputs[name].default_value = value
    times.inputs[0].default_value = mix.inputs[7].default_value[:3]
    for a, b in ((way.outputs["Generated"], flat.inputs[0]), (flat.outputs[0], level.inputs[0]), (level.outputs[0], side.inputs[0]), (side.outputs["Value"], add.inputs[0]),
                 (way.outputs["Generated"], parts.inputs[0]), (parts.outputs["Z"], rises.inputs["Value"]), (add.outputs[0], much.inputs[0]), (rises.outputs[0], much.inputs[1]),
                 (much.outputs[0], times.inputs["Scale"]), (times.outputs[0], mix.inputs[7])):
        links.new(a, b)
    links.new(mix.outputs[2], background.inputs["Color"])
    return "It stands alone, so there is a photographer's paper under and behind it, which goes by itself when a ground, a room or a sky comes; backdrop NONE leaves it out, or a colour changes it"
