# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Ready-made materials. All are procedural, so they cost almost no graphics
memory and need no downloaded pictures.
"""

import bpy
import numpy as np

# key: (label, base colour as sRGB hex, roughness, metallic, pattern, extra inputs)
PRESETS = {
    'OAK': ("Oak wood", "#C29661", 0.45, 0.0, 'WOOD', {}),
    'WALNUT': ("Walnut wood", "#6B4A30", 0.4, 0.0, 'WOOD', {}),
    'PAINT': ("Painted white", "#F3F1EA", 0.35, 0.0, None, {}),
    'PINE': ("Painted green", "#17664F", 0.35, 0.0, None, {}),
    'PLASTIC': ("Glossy plastic", "#FF5A6E", 0.18, 0.0, None, {}),
    'METAL': ("Brushed steel", "#B9BEC2", 0.32, 1.0, 'BRUSHED', {}),
    'GOLD': ("Gold", "#E8B65A", 0.22, 1.0, None, {}),
    'STONE': ("Stone", "#8E8B85", 0.85, 0.0, 'STONE', {}),
    'FABRIC': ("Cloth", "#4A6A8A", 0.95, 0.0, 'STONE', {"Sheen Weight": 0.6}),
    'CLAY': ("Clay", "#B9795A", 0.75, 0.0, None, {}),
    'RUBBER': ("Black rubber", "#1B1D1F", 0.7, 0.0, None, {}),
    'GLASS': ("Glass", "#EAF4F2", 0.03, 0.0, None, {"Transmission Weight": 1.0, "IOR": 1.45}),
}

_TAG = "aratasi_material"
_OTHER = "aratasi_other_glass"  # The name of the same glass for thinner or thicker things.


def srgb_to_linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def linear_to_srgb(value):
    return value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def hex_color(text, alpha=1.0):
    """Linear RGBA from ``#RRGGBB``."""
    text = text.lstrip("#")
    if len(text) != 6:
        raise ValueError("colour must look like #RRGGBB, not {!r}".format(text))
    return tuple(srgb_to_linear(int(text[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (alpha,)


def _principled(material):
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    node = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if node is None:
        node = tree.nodes.new("ShaderNodeBsdfPrincipled")
        output = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
        if output is None:
            output = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(node.outputs[0], output.inputs["Surface"])
    return tree, node


def _add_pattern(tree, bsdf, color, pattern):
    """Vary the base colour with noise, stretched into grain for wood and brushed metal."""
    coords = tree.nodes.new("ShaderNodeTexCoord")
    mapping = tree.nodes.new("ShaderNodeMapping")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    coords.location = (-1100, 200)
    mapping.location = (-900, 200)
    noise.location = (-700, 200)
    ramp.location = (-450, 200)

    scale, detail, spread = {
        'WOOD': ((1.5, 18.0, 18.0), 6.0, 0.55),
        'BRUSHED': ((1.0, 60.0, 60.0), 3.0, 0.12),
        'STONE': ((9.0, 9.0, 9.0), 8.0, 0.4),
    }[pattern]
    mapping.inputs["Scale"].default_value = scale
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = detail

    elements = ramp.color_ramp.elements
    elements[0].position = 0.3
    elements[0].color = tuple(c * (1.0 - spread) for c in color[:3]) + (1.0,)
    elements[1].position = 0.7
    elements[1].color = tuple(min(c * (1.0 + spread * 0.4), 1.0) for c in color[:3]) + (1.0,)

    tree.links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])


def in_metres(material, size):
    """
    Make the pattern of a material ``size`` metres wide wherever it is, instead of growing with the thing it is on:
    planks are as wide on a barn as on a box.
    """
    tree = material.node_tree
    coords = next((n for n in tree.nodes if n.bl_idname == 'ShaderNodeTexCoord'), None)
    mapping = next((n for n in tree.nodes if n.bl_idname == 'ShaderNodeMapping'), None)
    if coords is None or mapping is None:
        return False
    # Its own sides times how far it is stretched are metres, and still turn with the thing.
    stretch = tree.nodes.new("ShaderNodeAttribute")
    stretch.attribute_type, stretch.attribute_name = 'OBJECT', "scale"
    metres = tree.nodes.new("ShaderNodeVectorMath")
    metres.operation = 'MULTIPLY'
    stretch.location, metres.location = (-1300, 0), (-1080, 60)
    tree.links.new(coords.outputs["Object"], metres.inputs[0])
    tree.links.new(stretch.outputs["Vector"], metres.inputs[1])
    tree.links.new(metres.outputs[0], mapping.inputs["Vector"])
    scale = mapping.inputs["Scale"].default_value
    most = max(scale)
    mapping.inputs["Scale"].default_value = [s / most / size for s in scale]
    return True


def create(name, color, roughness=0.5, metallic=0.0, pattern=None, extra=None):
    """A new Principled material. ``color`` is linear RGBA."""
    material = bpy.data.materials.new(name)
    tree, bsdf = _principled(material)
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    for socket, value in (extra or {}).items():
        if socket in bsdf.inputs:
            bsdf.inputs[socket].default_value = value
    if pattern:
        _add_pattern(tree, bsdf, color, pattern)
    # What Solid view shows.
    material.diffuse_color = color
    material.roughness = roughness
    material.metallic = min(metallic, 0.4)  # There is nothing around it to mirror there: more would be nearly black.
    return material


def metal(material):
    """How much of a metal it is in the finished picture. Solid view is given less, see create()."""
    socket = next((n.inputs["Metallic"] for n in material.node_tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None) \
        if material.node_tree else None
    return material.metallic if socket is None or socket.is_linked else socket.default_value


def preset(key):
    """The shared material for a preset, made on first use."""
    label, color, roughness, metallic, pattern, extra = PRESETS[key]
    for material in bpy.data.materials:
        if material.get(_TAG) == key and material.library is None:
            return material
    material = create(label, hex_color(color), roughness, metallic, pattern, extra)
    material[_TAG] = key
    return material


def _lets_through(material):
    """Whether one looks through it, as through glass or water."""
    shader = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if material is not None and material.node_tree is not None else None
    return shader is not None and not shader.inputs["Transmission Weight"].is_linked and shader.inputs["Transmission Weight"].default_value > 0.3


def _is_thin(obj):
    """Whether there is little inside: a pane, or a glass to drink from. A ball of glass bends what is behind it, those do not."""
    if obj.type != 'MESH' or not len(obj.data.polygons) or len(obj.data.loop_triangles) > 1_000_000:
        return False
    mesh = obj.data
    mesh.calc_loop_triangles()
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    points = (points.reshape(-1, 3) - points.reshape(-1, 3).mean(axis=0)).astype(np.float64) * np.array(obj.matrix_world.to_scale())
    corners = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    a, b, c = (points[corners.reshape(-1, 3)[:, i]] for i in range(3))
    across = np.cross(b - a, c - a)
    area, volume = np.linalg.norm(across, axis=1).sum() / 2, abs((a * np.cross(b, c)).sum() / 6)
    return area > 0 and 2 * volume / area < 0.1 * float(np.sort(np.ptp(points, axis=0))[1])


def see_through(material):
    """In quick pictures too, what is behind glass and water is seen through it, and not only the sky."""
    material.use_raytrace_refraction = True
    for scene in {bpy.context.scene} - {None}:
        if not scene.eevee.use_raytracing:
            scene.eevee.use_raytracing = True
            scene.eevee.ray_tracing_options.resolution_scale = '1'


def _for_shape(obj, material):
    """Glass as thick as the thing: the same one is not right for a pane and for a ball."""
    see_through(material)
    wanted = 'SLAB' if _is_thin(obj) else 'SPHERE'
    if material.thickness_mode == wanted:
        return material
    others = [o for o in bpy.data.objects if o != obj and o.data != obj.data and any(slot.material == material for slot in o.material_slots)]
    if others:
        name = material.get(_OTHER, "")
        if name in bpy.data.materials and bpy.data.materials[name].thickness_mode == wanted:
            return bpy.data.materials[name]
        first, material = material, material.copy()
        if _TAG in material:
            del material[_TAG]
        first[_OTHER], material[_OTHER] = material.name, first.name
    material.thickness_mode = wanted
    return material


def assign(obj, material):
    """Give the whole object one material."""
    if obj.data is None or not hasattr(obj.data, "materials"):
        raise ValueError("{:s} cannot have a material".format(obj.name))
    if _lets_through(material):
        material = _for_shape(obj, material)
    materials = obj.data.materials
    if not materials:
        materials.append(material)
    else:
        for index in range(len(materials)):
            materials[index] = material


def has_pictures(material):
    """Whether a material shows more than one colour: a texture, a label, or what time left on a thing."""
    return material is not None and material.node_tree is not None and any(
        node.type == 'TEX_IMAGE' and node.image is not None for node in material.node_tree.nodes)


def own_socket(material, name, plain=True):
    """
    The input that holds a plain value of a material, such as its Base Color, or ``None`` if a texture decides it. It is looked for under
    what lies on the thing: rust and dirt, labels, and paint. Without ``plain``, it is that input also if a texture is joined to it.
    """
    tree = material and material.node_tree
    if not tree:
        return None
    node = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    socket, word = node.inputs.get(name) if node is not None else None, {"Base Color": "Color"}.get(name, name)
    while socket is not None and socket.is_linked:
        node = socket.links[0].from_node
        if "aratasi_layer" in node and node.type == 'GROUP':
            socket = node.inputs.get(word)
        elif node.type == 'MIX' and ("aratasi_mixes" in node or node.name.startswith("Paint over")):
            socket = next(s for s in node.inputs if s.enabled and s.name == "A")
        else:
            return None if plain else socket
    return socket


def base_color_socket(material):
    """The Base Color of a material if it is a plain one, or ``None``."""
    return own_socket(material, "Base Color")
