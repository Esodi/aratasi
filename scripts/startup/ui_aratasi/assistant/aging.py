# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What time does to a surface: rust, worn edges, dirt, moss, dust, scratches, rain.

All of it follows the shape. Where a thing has edges and hollows is worked out once, by light, and kept as a small picture of its
own, so that it is the same in every renderer. How much of the surface a layer covers is not guessed: its reach is set so that
the share that was asked for is covered, counted on the surface. Layers lie over whatever the material was, in the order in which
they come in life, and can be taken away again one by one.
"""

import json
import math

import bpy
import numpy as np

from .. import materials, stages, weave
from . import baking, breeze, painting
from .base import ToolError, find, find_mesh, one_line

LAYERS = "aratasi_layers"  # On a material: what lies on it, as JSON.
_NODE = "aratasi_layer"  # On a node: which layer it is, or a helper of theirs.
_MAP = "aratasi_wear"  # On the picture of edges and hollows: for which shape and which width it was made.
_METRES = "aratasi_metres"  # On that picture too: how many metres its side is on the surface.
_PLACES = "Wear"  # The UV map of that picture.
_MOST_AT_ONCE = 24

# In the order in which they come to lie on each other: how much of the surface 100 % is, how soft the border, the usual colour,
# and the usual amount.
KINDS = {
    'WORN': (1.0, 0.012, "#8F9296", 12), 'CRACKS': (0.16, 0.02, "#2A2521", 40), 'RUST': (1.0, 0.022, "#7A4125", 30), 'SCRATCHES': (0.12, 0.02, "#C9CBCC", 40),
    'STAINS': (1.0, 0.12, "#2E2A24", 30), 'SOOT': (1.0, 0.2, "#0E0D0C", 35), 'DIRT': (1.0, 0.13, "#4B3A28", 35), 'MOSS': (1.0, 0.045, "#4E6B24", 30),
    'DUST': (1.0, 0.24, "#BDB2A0", 45), 'WET': (1.0, 0.06, "#000000", 60), 'SNOW': (1.0, 0.07, "#E9EEF4", 45)}
FALLS = {'DUST', 'SNOW'}  # 100 % of these is all that looks up.
UNDER = {'METAL': ((0.52, 0.53, 0.54), 1.0, 0.36), 'WOOD': ((0.42, 0.27, 0.14), 0.0, 0.7), 'PRIMER': ((0.5, 0.48, 0.44), 0.0, 0.75), 'STONE': ((0.46, 0.44, 0.41), 0.0, 0.9)}
_WORDS = {'WORN': "worn off", 'CRACKS': "cracks", 'RUST': "rust", 'SCRATCHES': "scratches", 'STAINS': "stains that ran down", 'SOOT': "soot", 'DIRT': "dirt", 'MOSS': "moss",
          'DUST': "dust", 'WET': "wetness", 'SNOW': "snow"}
_CHAIN = ("Color", "Roughness", "Metallic", "Height", "Open")


# -----------------------------------------------------------------------------
# Edges and hollows

def _shape_of(obj):
    """A mark that changes when the shape does."""
    mesh = obj.data
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    return [len(mesh.vertices), len(mesh.polygons), round(float(np.abs(points).sum()), 2), [round(s, 4) for s in obj.matrix_world.to_scale()],
            [(m.type, m.show_render) for m in obj.modifiers if m.type not in {'ARMATURE', 'NODES'}]]


def _worn(obj, width):
    """The picture of where edges (red), hollows (green) and sheltered places (blue) are. Made once for a shape and a width."""
    mark = json.dumps([_shape_of(obj), round(width, 6)])
    for image in bpy.data.images:
        if image.get(_MAP) == mark and image.get("aratasi_of") == obj.data.name and _PLACES in obj.data.uv_layers:
            return image
    mesh = obj.data
    if _PLACES in mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[_PLACES])
    painting._flat(obj, _PLACES)
    corners, flat = painting._triangles(obj, mesh.uv_layers[_PLACES])
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum() / 2
    used = max(painting._flat_size(flat).sum() / 2, 1e-6)
    side = int(np.clip(2 ** math.ceil(math.log2(max(math.sqrt(area / used) / (width / 3.5), 1))), 512, 4096))
    image = bpy.data.images.new("{:s} edges and hollows".format(obj.name), side, side, alpha=True)
    image.colorspace_settings.name = 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    image[_METRES] = float(math.sqrt(area / used))
    made, w, shines = baking.shining("Edges")
    try:
        # A normal that is averaged over the neighbourhood differs from the real one where the surface bends.
        soft = w.node('ShaderNodeBevel', (("Radius", width),), samples=6).outputs[0]
        bend = w.node('ShaderNodeVectorMath', ((0, soft), (1, w.node('ShaderNodeNewGeometry').outputs["Normal"])), operation='DOT_PRODUCT').outputs["Value"]
        bend = w.math('MAXIMUM', w.math('SUBTRACT', w.math('SUBTRACT', 1.0, bend), 0.012), 0.0)
        bend = w.math('DIVIDE', bend, w.math('ADD', bend, 0.12))  # The nearer to the edge the more, whatever its angle is.
        near, far = (w.node('ShaderNodeAmbientOcclusion', (("Distance", reach),), only_local=True, samples=6).outputs["AO"] for reach in (width * 1.6, max(width * 9, 0.12 * max(obj.dimensions))))
        edge = w.math('MULTIPLY', bend, w.ramp(near, 0.62, 0.9))  # What bends inwards is a hollow, not an edge.
        both = w.node('ShaderNodeCombineColor', ((0, edge), (1, w.math('SUBTRACT', 1.0, near)), (2, w.math('SUBTRACT', 1.0, far))))
        w.tree.links.new(both.outputs[0], shines)
        with baking.ready(obj, 12, alone=True) as shine:
            obj.data.uv_layers.active = obj.data.uv_layers[_PLACES]
            shine(made, image, max(side // 128, 4))
    except Exception:
        bpy.data.images.remove(image)
        raise
    finally:
        bpy.data.materials.remove(made)
    image.pack()
    for old in [i for i in bpy.data.images if i != image and i.get("aratasi_of") == mesh.name and _MAP in i]:
        old.user_remap(image)
        bpy.data.images.remove(old)
    image[_MAP], image["aratasi_of"] = mark, mesh.name
    return image


# -----------------------------------------------------------------------------
# The nodes of the layers

def _place():
    """Nodes that say where on the thing one is: in metres and upright as it stood, how much it looks up, how high it is, and the picture's three numbers."""
    name = "Aratasi place on a thing"
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    tree = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    for word, kind in (("Own place", 'Vector'), ("Row X", 'Vector'), ("Row Y", 'Vector'), ("Row Z", 'Vector'), ("Turned", 'Float'), ("Low", 'Float'), ("High", 'Float')):
        tree.interface.new_socket(word, in_out='INPUT', socket_type='NodeSocket' + kind)
    for word, kind in (("Place", 'Vector'), ("Looks up", 'Float'), ("Height", 'Float')):
        tree.interface.new_socket(word, in_out='OUTPUT', socket_type='NodeSocket' + kind)
    w = weave.Weave(tree)
    into, end = tree.nodes.new('NodeGroupInput').outputs, tree.nodes.new('NodeGroupOutput').inputs

    def dot(a, b):
        return w.node('ShaderNodeVectorMath', ((0, a), (1, b)), operation='DOT_PRODUCT').outputs["Value"]
    rows = [dot(into["Own place"], into["Row " + axis]) for axis in "XYZ"]
    place = w.node('ShaderNodeCombineXYZ', tuple(enumerate(rows))).outputs[0]
    faces = w.node('ShaderNodeVectorTransform', (("Vector", w.node('ShaderNodeNewGeometry').outputs["Normal"]),), vector_type='NORMAL', convert_from='WORLD', convert_to='OBJECT').outputs[0]
    # Where a stretched thing really faces: the rows are crossed with each other for that.
    really = w.node('ShaderNodeCombineXYZ', tuple((i, dot(faces, w.vector('CROSS_PRODUCT', into["Row " + a], into["Row " + b]))) for i, (a, b) in enumerate(("YZ", "ZX", "XY")))).outputs[0]
    up = w.math('MULTIPLY', w.node('ShaderNodeSeparateXYZ', ((0, w.vector('NORMALIZE', really)),)).outputs[2], into["Turned"])
    high = w.math('DIVIDE', w.math('SUBTRACT', rows[2], into["Low"]), w.math('MAXIMUM', w.math('SUBTRACT', into["High"], into["Low"]), 1e-6))
    for socket, value in zip(end, (place, up, w.math('MINIMUM', w.math('MAXIMUM', high, 0.0), 1.0))):
        tree.links.new(value, socket)
    return tree


def _lines(w, flat):
    """Long thin lines in several directions. ``flat`` runs along the surface, so that they are long on every side of a thing."""
    most = None
    for i, (turn, long_, thin) in enumerate(((0.35, 0.9, 0.013), (1.1, 1.6, 0.017), (1.9, 0.7, 0.011), (2.6, 2.2, 0.02))):
        turned = w.node('ShaderNodeVectorRotate', (("Vector", flat), ("Angle", turn)), rotation_type='Z_AXIS').outputs[0]
        level = w.noise(w.vector('ADD', w.vector('MULTIPLY', turned, (1 / long_, 1 / thin, 0.0)), (i * 17.3, i * 9.1, i * 5.7)), 1.0, 1.0, 0.3)
        most = level if most is None else w.math('MAXIMUM', most, level)
    return w.math('MULTIPLY', w.math('SUBTRACT', most, 0.45), 2.4)


def _layer(kind):
    """The nodes of one kind of layer: what is under it goes in, what is seen comes out."""
    name = "Aratasi " + _WORDS[kind]
    known = bpy.data.node_groups.get(name)
    if known is not None:
        return known
    tree = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    for word, sort in (("Color", 'Color'), ("Roughness", 'Float'), ("Metallic", 'Float'), ("Height", 'Float'), ("Open", 'Float'), ("Place", 'Vector'), ("Looks up", 'Float'), ("How high", 'Float'),
                       ("Edges", 'Color'), ("Level", 'Float'), ("Soft", 'Float'), ("Pattern", 'Float'), ("Tone", 'Color'), ("Strength", 'Float'), ("Under", 'Vector'), ("Flat", 'Vector')):
        tree.interface.new_socket(word, in_out='INPUT', socket_type='NodeSocket' + sort)
    for word, sort in (("Color", 'Color'), ("Roughness", 'Float'), ("Metallic", 'Float'), ("Height", 'Float'), ("Open", 'Float'), ("Score", 'Float'), ("Share", 'Float')):
        tree.interface.new_socket(word, in_out='OUTPUT', socket_type='NodeSocket' + sort)
    w = weave.Weave(tree)
    into, end = tree.nodes.new('NodeGroupInput').outputs, tree.nodes.new('NodeGroupOutput').inputs
    grain, place, tone = into["Pattern"], into["Place"], into["Tone"]
    parts = w.node('ShaderNodeSeparateColor', ((0, into["Edges"]),)).outputs
    edge, hollow, shelter = parts[0], parts[1], parts[2]
    up, down = w.math('MAXIMUM', into["Looks up"], 0.0), w.math('MAXIMUM', w.math('MULTIPLY', into["Looks up"], -1.0), 0.0)
    own = w.vector('DIVIDE', place, w.node('ShaderNodeCombineXYZ', ((0, grain), (1, grain), (2, grain))).outputs[0])

    def total(*pairs):
        found = None
        for value, much in pairs:
            term = w.math('MULTIPLY', value, much)
            found = term if found is None else w.math('ADD', found, term)
        return found

    def times(value, much):
        return w.math('MULTIPLY', value, much)

    def toned(factor):
        return w.node('ShaderNodeVectorMath', ((0, tone), ("Scale", factor)), operation='SCALE').outputs[0]
    patches, fine = w.noise(own, 1.0, 6.0, 0.6), w.noise(own, 7.0, 4.0, 0.62)
    if kind == 'RUST':
        score = total((edge, 0.42), (hollow, 0.32), (shelter, 0.12), (patches, 0.72), (fine, 0.24))
    elif kind == 'WORN':
        score = total((edge, 0.8), (patches, 0.6), (fine, 0.34), (hollow, -0.35))
    elif kind == 'SCRATCHES':
        score = total((_lines(w, w.vector('DIVIDE', into["Flat"], w.node('ShaderNodeCombineXYZ', ((0, grain), (1, grain), (2, grain))).outputs[0])), 0.8), (patches, 0.3), (edge, 0.08))
    elif kind == 'CRACKS':
        bent = w.vector('ADD', own, w.scaled(w.vector('SUBTRACT', w.node('ShaderNodeTexNoise', (("Vector", own), ("Scale", 2.2), ("Detail", 4.0))).outputs["Color"], (0.5, 0.5, 0.5)), 0.55))
        gaps = [w.node('ShaderNodeTexVoronoi', (("Vector", bent), ("Scale", scale)), feature='DISTANCE_TO_EDGE').outputs[0] for scale in (0.9, 2.6)]
        score = total((w.math('MAXIMUM', w.math('SUBTRACT', 1.0, times(gaps[0], 5.0)), w.math('SUBTRACT', 0.88, times(gaps[1], 9.0))), 0.8), (patches, 0.55), (hollow, 0.1))
    elif kind == 'STAINS':
        apart = w.node('ShaderNodeSeparateXYZ', ((0, own),)).outputs
        run = w.node('ShaderNodeCombineXYZ', ((0, times(apart[0], 7.0)), (1, times(apart[1], 7.0)), (2, times(apart[2], 0.28)))).outputs[0]
        steep = w.math('SUBTRACT', 1.0, w.math('ABSOLUTE', into["Looks up"]))
        score = total((w.math('MULTIPLY', w.noise(run, 1.0, 4.0, 0.55), steep), 0.9), (shelter, 0.3), (hollow, 0.15), (patches, 0.25))
    elif kind == 'SOOT':
        score = total((patches, 0.7), (into["How high"], 0.25), (hollow, 0.2), (fine, 0.1))
    elif kind == 'DIRT':
        low = w.math('POWER', w.math('SUBTRACT', 1.0, into["How high"]), 3.0)
        score = total((hollow, 0.6), (shelter, 0.42), (low, 0.2), (patches, 0.42), (fine, 0.12))
    elif kind == 'MOSS':
        score = total((up, 0.42), (hollow, 0.34), (shelter, 0.3), (patches, 0.6), (fine, 0.16), (down, -0.9))
    elif kind == 'DUST':
        score = total((w.math('POWER', up, 1.5), 0.85), (hollow, 0.3), (patches, 0.22), (fine, 0.05))
    elif kind == 'WET':
        score = total((up, 0.3), (hollow, 0.35), (patches, 0.7), (down, -0.5))
    else:
        score = total((up, 1.0), (patches, 0.3), (hollow, 0.1), (shelter, -0.25))
    low, high = w.math('SUBTRACT', into["Level"], into["Soft"]), w.math('ADD', into["Level"], into["Soft"])
    share = w.node('ShaderNodeMapRange', ((0, score), (1, low), (2, high), (3, 0.0), (4, 1.0)), interpolation_type='SMOOTHSTEP').outputs[0]
    strong = w.math('MULTIPLY', share, into["Strength"])

    color, rough, metal, height, shut = tone, 0.9, 0.0, 0.0, 1.0
    under, before = into["Color"], into["Roughness"]
    if kind == 'RUST':
        color = w.mix(w.ramp(fine, 0.34, 0.62), toned(0.36), tone)
        color = w.mix(times(w.ramp(w.noise(own, 3.1, 5.0, 0.7), 0.54, 0.76), 0.6), color, w.vector('MULTIPLY', toned(1.4), (1.0, 1.12, 1.0)))
        rough, height = w.math('ADD', 0.78, times(fine, 0.3)), w.math('MULTIPLY', w.math('ADD', 0.3, fine), 0.012)
        # It stains what is around it before it eats through.
        halo = w.node('ShaderNodeMapRange', ((0, score), (1, w.math('SUBTRACT', into["Level"], 0.1)), (2, into["Level"]), (3, 0.0), (4, 0.6)), interpolation_type='SMOOTHSTEP').outputs[0]
        halo = w.math('MULTIPLY', halo, into["Strength"])
        under = w.mix(halo, under, w.vector('MULTIPLY', w.node('ShaderNodeVectorMath', ((0, under), (1, (0.6, 0.42, 0.3))), operation='MULTIPLY').outputs[0], (1.0, 1.0, 1.0)))
        before = w.math('ADD', before, w.math('MULTIPLY', halo, 0.25))
    elif kind == 'WORN':
        look = w.node('ShaderNodeSeparateXYZ', ((0, into["Under"]),)).outputs  # How much of a metal it is, and how rough.
        color, metal = w.mix(times(fine, 0.35), tone, toned(0.7)), look[0]
        rough, height = w.math('ADD', look[1], times(w.math('SUBTRACT', fine, 0.5), 0.4)), -0.006
        rim = w.node('ShaderNodeMapRange', ((0, score), (1, w.math('SUBTRACT', into["Level"], 0.05)), (2, into["Level"]), (3, 0.0), (4, 0.4)), interpolation_type='SMOOTHSTEP').outputs[0]
        under = w.mix(w.math('MULTIPLY', rim, into["Strength"]), under, (0.62, 0.6, 0.56, 1.0))  # Paint is thin and pale around a bare place.
    elif kind == 'SCRATCHES':
        color, metal = w.mix(0.45, into["Color"], tone), into["Metallic"]
        rough, height = w.math('MINIMUM', w.math('ADD', before, 0.22), 1.0), -0.0016
    elif kind == 'CRACKS':
        color, rough, height = w.mix(0.8, into["Color"], tone), 0.95, -0.03
    elif kind == 'STAINS':
        color, metal, rough, shut = w.mix(0.7, into["Color"], tone), into["Metallic"], w.math('MINIMUM', w.math('ADD', before, 0.15), 1.0), 0.5
    elif kind == 'SOOT':
        color, rough = w.mix(times(fine, 0.25), tone, toned(2.5)), 0.94
    elif kind == 'DIRT':
        color, rough, height = w.mix(w.ramp(fine, 0.35, 0.7), toned(0.65), toned(1.2)), 0.95, times(fine, 0.004)
    elif kind == 'MOSS':
        tufts = w.noise(own, 22.0, 3.0, 0.7)
        color = w.mix(w.ramp(tufts, 0.3, 0.7), toned(0.35), w.vector('MULTIPLY', toned(1.5), (1.1, 1.05, 0.8)))
        color = w.mix(times(w.ramp(patches, 0.5, 0.75), 0.5), color, w.vector('MULTIPLY', tone, (1.7, 1.3, 0.7)))
        rough, height = 1.0, w.math('ADD', 0.02, times(tufts, 0.06))
    elif kind == 'DUST':
        color, rough = w.mix(times(fine, 0.4), tone, toned(0.86)), 0.96
    elif kind == 'WET':
        color, metal, rough, shut = w.vector('MULTIPLY', into["Color"], (0.58, 0.58, 0.6)), into["Metallic"], 0.05, 0.0
    else:
        color, rough, height = w.mix(times(fine, 0.3), tone, toned(0.93)), 0.62, w.math('ADD', 0.1, times(patches, 0.12))
    seen = w.math('MULTIPLY', strong, 0.75) if kind in {'DUST', 'STAINS'} else w.math('MULTIPLY', strong, 0.9) if kind == 'DIRT' else strong

    def between(one, other):
        return w.math('ADD', w.math('MULTIPLY', one, w.math('SUBTRACT', 1.0, seen)), w.math('MULTIPLY', other, seen))
    raised = w.math('MULTIPLY', w.math('MULTIPLY', height, grain), strong)
    below = w.math('MULTIPLY', into["Height"], w.math('SUBTRACT', 1.0, times(strong, {'WET': 0.6, 'SNOW': 0.9, 'MOSS': 0.6}.get(kind, 0.0))))
    results = {"Color": w.mix(seen, under, color), "Roughness": between(before, rough), "Metallic": between(into["Metallic"], metal), "Height": w.math('ADD', below, raised),
               "Open": w.math('MULTIPLY', into["Open"], w.math('SUBTRACT', 1.0, times(seen, shut))), "Score": score, "Share": seen}
    for word, value in results.items():
        tree.links.new(value, end[word])
    return tree


# -----------------------------------------------------------------------------
# Onto a material and off again

def layers_of(material):
    """What lies on a material: a dictionary of kinds, or an empty one."""
    if material is None or LAYERS not in material:
        return {}
    try:
        return json.loads(material[LAYERS])
    except ValueError:
        return {}


def _picture(material):
    return next((n.image for n in material.node_tree.nodes if n.get(_NODE) == "helper" and n.bl_idname == 'ShaderNodeTexImage'), None)


def _fits(material, obj):
    """Whether the layers on a material were made for this shape. A material may have come from something else."""
    image = _picture(material) if layers_of(material) else None
    return image is not None and _PLACES in obj.data.uv_layers and (image.get("aratasi_of") == obj.data.name or json.loads(image[_MAP])[0] == json.loads(json.dumps(_shape_of(obj))))


def lowest(material):
    """The nodes of the layer that lies directly on the material, or None. What was joined to the surface before is joined to them."""
    tree = material.node_tree if material is not None else None
    found = [n for n in tree.nodes if n.get(_NODE) in KINDS] if tree is not None else []
    return min(found, key=lambda n: list(KINDS).index(n[_NODE])) if found else None


def _hand(tree, one, other):
    """``other`` gets what ``one`` has: its link, or its value."""
    if one.is_linked:
        tree.links.new(one.links[0].from_socket, other)
    else:
        for link in list(other.links):
            tree.links.remove(link)
        other.default_value = one.default_value


ENDS = (("Color", "Base Color"), ("Roughness", "Roughness"), ("Metallic", "Metallic"))
_THROUGH = ("Transmission Weight", "Emission Strength", "Subsurface Weight", "Coat Weight", "Sheen Weight")


def strip(material):
    """Take every layer off; the material is as it was."""
    tree, shader, first = material.node_tree, painting.surface_of(material), lowest(material)
    if first is None or shader is None:
        return
    for word, name in ENDS:
        _hand(tree, first.inputs[word], shader.inputs[name])
    for node in [n for n in tree.nodes if n.get(_NODE) == "through"]:
        _hand(tree, node.inputs[0], shader.inputs[node["aratasi_input"]])
    bump = next((n for n in tree.nodes if n.get(_NODE) == "bump"), None)
    if bump is not None:
        if bump.inputs["Normal"].is_linked:
            tree.links.new(bump.inputs["Normal"].links[0].from_socket, shader.inputs["Normal"])
        else:
            for link in list(shader.inputs["Normal"].links):
                tree.links.remove(link)
    for node in [n for n in tree.nodes if _NODE in n]:
        tree.nodes.remove(node)
    if LAYERS in material:
        del material[LAYERS]


def _matrix(obj):
    """From the thing's own directions to metres that stand upright as it does now, without where it is."""
    return np.array(obj.matrix_world.to_3x3())


def _heights(obj):
    box = np.array([corner[:] for corner in obj.bound_box]) @ _matrix(obj).T
    return float(box[:, 2].min()), float(box[:, 2].max())


def _where(w, obj, image):
    """What every layer asks, by the name of its input. ``obj`` gives its size and which way is up."""
    tree, matrix = w.tree, _matrix(obj)
    if skinned(obj):  # The pattern goes along with a body that bends.
        obj.add_rest_position_attribute = True
        own = w.node('ShaderNodeAttribute', attribute_name="rest_position").outputs["Vector"]
    else:
        own = w.node('ShaderNodeTexCoord').outputs["Object"]
    group = tree.nodes.new('ShaderNodeGroup')
    group.node_tree = _place()
    tree.links.new(own, group.inputs["Own place"])
    for row, axis in zip(matrix, "XYZ"):
        group.inputs["Row " + axis].default_value = [float(v) for v in row]
    group.inputs["Turned"].default_value = -1.0 if np.linalg.det(matrix) < 0 else 1.0
    group.inputs["Low"].default_value, group.inputs["High"].default_value = _heights(obj)
    flat = w.node('ShaderNodeUVMap', uv_map=_PLACES)
    picture = w.node('ShaderNodeTexImage', (("Vector", flat.outputs[0]),))
    picture.image, picture.interpolation = image, 'Linear'
    return {"Place": group.outputs["Place"], "Looks up": group.outputs["Looks up"], "How high": group.outputs["Height"], "Edges": picture.outputs["Color"],
            "Flat": w.scaled(flat.outputs[0], image.get(_METRES, 1.0))}


def _joined(w, node, where, seed):
    """Every thing has a pattern of its own: the seed puts it at another place in it."""
    chance = np.random.default_rng(int(seed))
    for word, value in where.items():
        if word in {"Place", "Flat"}:
            value = w.vector('ADD', value, [float(v) for v in chance.uniform(-40, 40, 3)])
        w.tree.links.new(value, node.inputs[word])


def skinned(obj):
    return any(m.type == 'ARMATURE' and m.object is not None for m in obj.modifiers)


def _set(node, how):
    """Everything about a layer that is a number."""
    for key, word in (("level", "Level"), ("soft", "Soft"), ("pattern", "Pattern"), ("strength", "Strength")):
        node.inputs[word].default_value = how[key]
    node.inputs["Tone"].default_value = (*how["tone"], 1.0)
    node.inputs["Under"].default_value = (*how.get("under", (0.0, 0.5)), 0.0)


def build(material, obj, image, layers):
    """Lay all layers on a material, the lowest first."""
    strip(material)
    if not layers:
        return
    tree, shader = material.node_tree, painting.surface_of(material)
    before = set(tree.nodes)
    w = weave.Weave(tree)
    where, last = _where(w, obj, image), None
    x, y = shader.location.x, shader.location.y
    order = [kind for kind in KINDS if kind in layers]
    for number, kind in enumerate(order):
        node = tree.nodes.new('ShaderNodeGroup')
        node.node_tree, node.label, node.name = _layer(kind), _WORDS[kind].capitalize(), "Layer " + kind.lower()
        node[_NODE] = kind
        node.location = x - 230 * (len(order) - number), y + 60
        _joined(w, node, where, layers[kind].get("seed", 1))
        _set(node, layers[kind])
        if last is None:
            for word, name in ENDS:
                _hand(tree, shader.inputs[name], node.inputs[word])
            node.inputs["Height"].default_value, node.inputs["Open"].default_value = 0.0, 1.0
        else:
            for word in _CHAIN:
                tree.links.new(last.outputs[word], node.inputs[word])
        last = node
    for name in _THROUGH:  # Rust does not glow, and no light goes through dirt.
        socket = shader.inputs.get(name)
        if socket is None or not socket.is_linked and not socket.default_value:
            continue
        less = tree.nodes.new('ShaderNodeMath')
        less.operation, less[_NODE], less["aratasi_input"] = 'MULTIPLY', "through", name
        _hand(tree, socket, less.inputs[0])
        tree.links.new(last.outputs["Open"], less.inputs[1])
        tree.links.new(less.outputs[0], socket)
    bump = tree.nodes.new('ShaderNodeBump')
    bump[_NODE] = "bump"
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 1.0, 1.0  # Heights are metres.
    if shader.inputs["Normal"].is_linked:
        tree.links.new(shader.inputs["Normal"].links[0].from_socket, bump.inputs["Normal"])
    tree.links.new(last.outputs["Height"], bump.inputs["Height"])
    tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    for word, name in ENDS:
        tree.links.new(last.outputs[word], shader.inputs[name])
    for node in set(tree.nodes) - before:
        if _NODE not in node:
            node[_NODE] = "helper"
            node.location = x - 230 * len(order) - 420, y - 300
    material[LAYERS] = json.dumps(layers)


# -----------------------------------------------------------------------------
# How much

def _scores(obj, image, kind, how):
    """How likely each bit of the surface is to be covered, how much of an edge and of a hollow it is, and whether it looks up."""
    side = min(512, image.size[0])
    made, w, shines = baking.shining("Score")
    picture = bpy.data.images.new("Score", side, side, alpha=True, float_buffer=True)
    picture.colorspace_settings.name = 'Non-Color'
    try:
        where = _where(w, obj, image)
        node = w.tree.nodes.new('ShaderNodeGroup')
        node.node_tree = _layer(kind)
        _joined(w, node, where, how["seed"])
        _set(node, dict(how, level=0.5))
        parts = w.node('ShaderNodeSeparateColor', ((0, where["Edges"]),)).outputs
        # Three numbers fit into a colour. What looks up is told from what is an edge by its sign.
        up = w.math('GREATER_THAN', where["Looks up"], 0.4)
        w.tree.links.new(w.node('ShaderNodeCombineColor', ((0, w.math('MULTIPLY', w.math('ADD', node.outputs["Score"], 1.0), 0.25)), (1, parts[0]),
                                                           (2, w.math('ADD', w.math('MULTIPLY', parts[1], 0.4), w.math('MULTIPLY', up, 0.5))))).outputs[0], shines)
        with baking.ready(obj, 1, alone=True) as shine:
            obj.data.uv_layers.active = obj.data.uv_layers[_PLACES]
            shine(made, picture, 0)
        found = baking.pixels_of(picture)
    finally:
        bpy.data.materials.remove(made)
        bpy.data.images.remove(picture)
    found = found[found[:, 0] > 1e-6]  # What is empty is black, and no score is as low as that.
    if not len(found):
        raise ToolError("{:s} has no surface that could be covered".format(one_line(obj.name)))
    up = found[:, 2] > 0.45
    return found[:, 0] * 4 - 1, found[:, 1], (found[:, 2] - 0.5 * up) / 0.4, up


def _share(scores, level, soft):
    t = np.clip((scores - level + soft) / (2 * soft), 0, 1)
    return t * t * (3 - 2 * t)


def _level(scores, soft, goal):
    """From where on the layer covers, so that this share of the surface is covered."""
    low, high = float(scores.min()) - 2 * soft, float(scores.max()) + 2 * soft
    if goal <= 0:
        return high
    if goal >= 1:
        return low
    for _ in range(40):
        middle = (low + high) / 2
        if _share(scores, middle, soft).mean() > goal:
            low = middle
        else:
            high = middle
    return (low + high) / 2


# -----------------------------------------------------------------------------
# The tool

def _things(names):
    """The meshes that are meant, with those that belong to them."""
    found, left = [], []
    for name in names:
        obj = find(name)
        for one in (obj, *(obj.children_recursive if obj.type != 'MESH' else ())):
            if one.type == 'MESH' and one.data.polygons and one not in found and not any(other.data is one.data for other in found):
                found.append(one)
            elif one.type in {'CURVE', 'SURFACE', 'META', 'FONT'}:
                left.append(one_line(one.name))
    if not found:
        raise ToolError("{:s} no mesh, and only a mesh has a surface that can age.{:s}".format("these are" if len(names) > 1 else "this is", " object.convert makes one of a curve or text" if left else ""))
    if len(found) > _MOST_AT_ONCE:
        raise ToolError("these are {:d} things; {:d} can be done at once, because the edges and hollows of each have to be worked out".format(len(found), _MOST_AT_ONCE))
    return found


def weather(args):
    """The tool ``weather``."""
    kind, amount = args.get("kind"), args.get("amount")
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    things = _things(args["names"])
    if amount == 0 or args.get("remove"):
        gone = 0
        for obj in things:
            for material in {slot.material for slot in obj.material_slots if slot.material is not None}:
                layers = layers_of(material)
                if kind and kind not in layers or not layers:
                    continue
                gone += 1
                image = _picture(material)
                breeze._forget(material.node_tree, 'nodes["Layer {:s}"]'.format(kind.lower()) if kind else 'nodes["Layer ')
                rest = {k: v for k, v in layers.items() if kind and k != kind}
                if rest and image is not None:
                    build(material, obj, image, rest)
                else:
                    strip(material)
        if not gone:
            raise ToolError("there is no {:s} on {:s}".format(_WORDS[kind] if kind else "layer", ", ".join(one_line(o.name) for o in things[:6])))
        return "took the {:s} off {:s}".format(_WORDS[kind] if kind else "layers", ", ".join(one_line(o.name) for o in things[:12]))
    if not kind:
        raise ToolError("give kind, what lies on it: " + ", ".join(KINDS))
    most, soft, usual, normal = KINDS[kind]
    amount = float(normal if amount is None else amount)
    grows = args.get("grows_from")
    for word, value in (("amount", amount), ("grows_from", grows)):
        if value is not None and not 0 <= value <= 100:
            raise ToolError("{:s} is in percent, from 0 to 100".format(word))
    if "size" in args and not args["size"] > 0:
        raise ToolError("size is the width of the pattern in metres")
    told, moves = [], None
    if grows is not None:
        rate = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
        first = int(args.get("first_frame", bpy.context.scene.frame_start))
        moves = first, first + max(int(round(float(args.get("seconds", 4)) * rate)), 1)
    for obj in things:
        obj = find_mesh(obj.name)
        size = sorted(obj.dimensions)
        if size[2] <= 0:
            continue
        middle = max(size[1], 0.12 * size[2])
        pattern = float(args.get("size", min(0.32 * middle, 1.2)))
        width = float(np.clip(0.16 * pattern, 0.0025 * size[2], 0.12 * size[2]))
        strange = [slot.material.name for slot in obj.material_slots if layers_of(slot.material) and not _fits(slot.material, obj)]
        kept = next((layers_of(m) for m in (slot.material for slot in obj.material_slots) if layers_of(m) and m.name not in strange), {})
        if kept and "size" not in args:
            width = next(iter(kept.values()))["width"]  # One picture of edges serves all layers.
        image = _worn(obj, width)
        tone = tuple(materials.hex_color(args.get("color") or usual)[:3])
        how = {"tone": tone, "pattern": pattern, "width": width, "soft": soft, "strength": float(np.clip(args.get("strength", 100), 0, 100)) / 100, "seed": int(args.get("seed", 1)), "level": 0.5}
        if kind == 'WORN':
            shade, metal, rough = UNDER[args.get("under", 'METAL')]
            how["under"] = (metal, rough)
            if "color" not in args:
                how["tone"] = shade
        scores, edge, hollow, up = _scores(obj, image, kind, how)
        whole = max(float(up.mean()), 0.02) if kind in FALLS else most  # What falls from above lies on what looks up.
        how["level"] = _level(scores, soft, amount / 100 * whole)
        share = _share(scores, how["level"], soft)
        how["covers"] = round(100 * float(share.mean()), 1)
        found, left = painting.own_materials(obj, strange)
        if not found:
            raise ToolError("{:s} has no ordinary surface that something could lie on ({:s})".format(one_line(obj.name), ", ".join(left)))
        for material in found:
            layers = dict(layers_of(material) or kept)
            layers[kind] = how
            tree = material.node_tree
            breeze._forget(tree, 'nodes["Layer {:s}"]'.format(kind.lower()))
            build(material, obj, image, layers)
            if moves:
                socket = tree.nodes["Layer " + kind.lower()].inputs["Level"]
                for step in range(9):
                    socket.default_value = _level(scores, soft, (grows + (amount - grows) * step / 8) / 100 * whole)
                    socket.keyframe_insert("default_value", frame=moves[0] + (moves[1] - moves[0]) * step / 8)
        parts = ["{:.0f} % of its {:s}".format(100 * share[some].mean(), word) for some, word in ((edge > 0.5, "edges"), (hollow > 0.35, "hollows"), (up, "sides that look up"), ((edge < 0.1) & (hollow < 0.1) & ~up, "other sides"))
                 if some.sum() > 0.004 * len(edge)]
        others = sum(other.data is obj.data for other in bpy.data.objects) - 1
        told.append("{:s}: {:s} on {:.3g} % of it ({:s}){:s}{:s}".format(
            one_line(obj.name), _WORDS[kind], 100 * share.mean(), ", ".join(parts), ", and on {:d} more of the same shape".format(others) if others else "",
            ". {:s} cannot carry it".format(", ".join(left)) if left else ""))
    if not told:
        raise ToolError("these things have no size")
    if moves:
        from . import alive
        alive._film(*moves)
        told.append("it goes from {:g} to {:g} % between frame {:d} and {:d}".format(grows, amount, *moves))
    return ". ".join(told)


def keep(objects):
    """What lies on things before they get another material: labels, and what time left. Give the answer to :func:`again` afterwards."""
    from . import labels
    found = {}
    for obj in objects:
        layers, picture = {}, ""
        for slot in obj.material_slots:
            layers = layers_of(slot.material)
            if layers and _fits(slot.material, obj):
                picture = _picture(slot.material).name
                break
        stuck = labels.keep(obj)
        if picture or stuck:
            found[obj.name] = layers if picture else {}, picture, stuck
    return found


def again(kept):
    """Lay the same layers on the new materials. Returns what was laid on again, in words."""
    from . import labels
    said, done = [], set()
    for name, (layers, picture, stuck) in kept.items():
        obj, image = bpy.data.objects.get(name), bpy.data.images.get(picture)
        if obj is None or obj.data in done:
            continue
        done.add(obj.data)
        for material in painting.own_materials(obj)[0]:
            labels.again(material, stuck)
            if image is not None:
                build(material, obj, image, layers)
        words = [_WORDS[kind] for kind in KINDS if kind in layers] + (["labels" if len(stuck) > 1 else "label"] if stuck else [])
        said.append("{:s} keeps its {:s}".format(one_line(name), " and ".join(words)))
    return ". ".join(said[:6])


def bounds_changed(obj):
    """Whether a thing was given another shape since its edges were worked out."""
    return any(image.get("aratasi_of") == obj.data.name and _MAP in image and json.loads(image[_MAP])[0] != json.loads(json.dumps(_shape_of(obj))) for image in bpy.data.images)

