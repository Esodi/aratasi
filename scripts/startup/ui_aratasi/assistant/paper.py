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
_REACH, _FADES = 7.0, 1.5  # In sizes of the thing: how far the paper goes, and from where on it fades.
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


def _bright(scene, places):
    """The light that comes from the lamps to flat places on the floor, watts a square metre."""
    total = np.zeros((len(places), 3))
    for lamp in scene.objects:
        if lamp.type != 'LIGHT' or lamp.hide_render:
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


def keep(scene):
    """After a change: the paper goes when there is a ground or a room now, and comes along when the thing on it has another size or place."""
    sheet = of(scene)
    if sheet is None:
        return
    middle, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
    from .. import motion
    low = min((motion._bounds(o)[0].z for o in lighting._subjects(scene, bpy.context.view_layer)), default=0.0)
    kept = list(sheet["aratasi_paper"])
    if max(abs(a - b) for a, b in zip(kept, (*middle.xy, radius, low))) < 0.02 * radius and len([o for o in scene.objects if lighting.FLOOR_TAG in o]) == 1:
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
    middle, radius = lighting.scene_bounds(scene, view_layer)
    from .. import motion
    low = min(motion._bounds(o)[0].z for o in lighting._subjects(scene, view_layer))
    reach, count = radius * _REACH, 96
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
    for name, value in (("From Min", radius * _FADES), ("From Max", reach * 0.97), ("To Min", 1.0), ("To Max", 0.0)):
        fade.inputs[name].default_value = value
    tree.links.new(place.outputs["Object"], far.inputs[0])
    tree.links.new(far.outputs["Value"], fade.inputs["Value"])
    tree.links.new(fade.outputs[0], shader.inputs["Alpha"])
    mesh.materials.append(material)
    sheet = bpy.data.objects.new("Studio paper", mesh)
    sheet.location = (middle.x, middle.y, low - radius * 4e-4)
    sheet[lighting.FLOOR_TAG], sheet["aratasi_backdrop"] = True, True
    sheet["aratasi_paper"], sheet["aratasi_light_of"], sheet["aratasi_paper_color"] = (middle.x, middle.y, radius, low), preset, wanted or ""
    scene.collection.objects.link(sheet)
    lighting.surround(scene, sheet, TAG)
    sheet.hide_select = True
    view_layer.update()
    # What is seen beyond it: the paper as it is lit further away, not as black as a real studio would be there.
    world, background = lighting._ensure_world(scene)
    glow = np.array(background.inputs["Color"].default_value[:3]) * background.inputs["Strength"].default_value
    ring = [(middle.x + radius * far * math.cos(a), middle.y + radius * far * math.sin(a), low) for a in np.linspace(0, math.tau, 12, endpoint=False) for far in (2.6, 4.5)]
    here = _bright(scene, ring).mean(axis=0) / math.pi
    seen = np.array(color) * (here + glow)
    nodes, links = world.node_tree.nodes, world.node_tree.links
    ray, mix = nodes.new("ShaderNodeLightPath"), nodes.new("ShaderNodeMix")
    ray.name, mix.name, mix.data_type = lighting.BACKDROP, lighting.BACKDROP + " color", 'RGBA'
    strength = max(background.inputs["Strength"].default_value, 1e-4)
    mix.clamp_result = False
    mix.inputs[6].default_value = background.inputs["Color"].default_value
    mix.inputs[7].default_value = (*[float(v) / strength for v in seen], 1.0)
    links.new(ray.outputs["Is Camera Ray"], mix.inputs[0])
    links.new(mix.outputs[2], background.inputs["Color"])
    return "It stands alone, so there is a photographer's paper under and behind it, which goes by itself when a ground, a room or a sky comes; backdrop NONE leaves it out, or a colour changes it"
