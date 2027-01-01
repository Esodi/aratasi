# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Materials out of the person's own pictures.

Such pictures come in sets: one with the colour, one that says how rough, one with the relief. Which is which is told from their
names, and checked against what is in them. They are laid on in metres, softly from side to side, so that a thing needs no
unwrapping. The relief of a normal map is worked back into real heights, whichever way its green runs.
"""

import math
import os
import re

import bpy
import numpy as np

from .. import desk, materials, project, stages, weave
from . import aging, files
from .base import ToolError, find, one_line

_SET = "aratasi_pictures"  # On a material: what it was made of.
_LARGEST_RELIEF = 2048

# The words for each kind of picture. The last word of a name that is one of these counts: "rusty_metal_rough_2k" is about roughness.
_KINDS = {
    'COLOR': "albedo basecolor diffuse diff color col colour alb bc base diffusecolor",
    'ROUGHNESS': "roughness rough rgh",
    'GLOSS': "glossiness gloss smoothness smooth glossy",
    'METAL': "metallic metalness metal met mtl metall",
    'NORMAL': "normal normals nor nrm norm nrml normalgl normaldx normalmap ddn",
    'HEIGHT': "height displacement disp bump depth heightmap relief",
    'SHADE': "ao ambientocclusion occlusion occ ambient",
    'ARM': "arm orm occlusionroughnessmetallic aorm",
    'MR': "metallicroughness roughnessmetallic",
    'OPACITY': "opacity alpha mask transparency cutout",
    'GLOW': "emissive emission emit glow selfillumination",
    'SPECULAR': "specular spec reflection refl specularlevel",
}
_LETTERS = {'n': 'NORMAL', 'r': 'ROUGHNESS', 'm': 'METAL', 'd': 'COLOR', 'h': 'HEIGHT', 'e': 'GLOW'}
_NO_NAME = {"k", "jpg", "jpeg", "png", "tif", "exr", "tx", "t", "gl", "dx", "opengl", "directx", "seamless", "texture", "map", *_LETTERS}
_BY_WORD = {word: kind for kind, words in _KINDS.items() for word in words.split()}
_SAID = {'COLOR': "colour", 'ROUGHNESS': "roughness", 'GLOSS': "gloss, turned into roughness", 'METAL': "metal", 'NORMAL': "relief", 'HEIGHT': "relief", 'SHADE': "shade in the hollows",
         'ARM': "shade, roughness and metal in one", 'MR': "roughness and metal in one", 'OPACITY': "see-through", 'GLOW': "glow", 'SPECULAR': "reflection"}


# -----------------------------------------------------------------------------
# Which picture is what

def _words(path):
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])|(?<=[a-z])(?=[A-Z])", " ", name)
    return [word for word in re.split(r"[^A-Za-z]+", name.replace("Ambient Occlusion", "ao")) if word]


def _kind_by_name(path):
    words = [word.lower() for word in _words(path)]
    if len(words) > 1 and words[-1] in _LETTERS:  # As game studios write it: T_Wall_N.
        return _LETTERS[words[-1]]
    pairs = [one + other for one, other in zip(words, words[1:])]
    for word, pair in zip(reversed(words), [*reversed(pairs), ""]):
        for text in (pair, word):
            if text in _BY_WORD:
                return _BY_WORD[text]
    return ""


def _small(image):
    copy = image.copy()
    try:
        copy.colorspace_settings.name = image.colorspace_settings.name
        copy.scale(96, 96)
        found = np.empty(96 * 96 * 4, np.float32)
        copy.pixels.foreach_get(found)
    finally:
        bpy.data.images.remove(copy)
    return found.reshape(-1, 4)


def _seems(image):
    """What a picture looks like by itself: 'NORMAL', 'GREY' or 'COLOR'."""
    pixels = _small(image)[:, :3]
    red, green, blue = pixels.mean(axis=0)
    length = np.linalg.norm(pixels * 2 - 1, axis=1)
    if blue > 0.6 and abs(red - 0.5) < 0.12 and abs(green - 0.5) < 0.12 and abs(np.median(length) - 1) < 0.15:
        return 'NORMAL'
    return 'GREY' if np.ptp(pixels, axis=1).mean() < 0.012 else 'COLOR'


def _load(path, colored):
    space = 'sRGB' if colored else 'Non-Color'
    if path.lower().endswith((".exr", ".hdr")):
        space = 'Linear Rec.709' if colored else 'Non-Color'
    for image in bpy.data.images:
        if image.filepath and image.colorspace_settings.name == space and os.path.normcase(os.path.abspath(bpy.path.abspath(image.filepath))) == os.path.normcase(os.path.abspath(path)):
            return image
    try:
        image = bpy.data.images.load(path, check_existing=False)
    except RuntimeError:
        raise ToolError("{:s} could not be read".format(one_line(os.path.basename(path)))) from None
    if not image.size[0] or not image.size[1]:
        bpy.data.images.remove(image)
        raise ToolError("{:s} is empty or no picture".format(one_line(os.path.basename(path))))
    image.colorspace_settings.name = space
    return image


def sort_out(paths):
    """``({kind: image}, what was left out, in words)`` for the pictures of one set."""
    found, spare, notes = {}, [], []
    for path in paths:
        kind, name = _kind_by_name(path), one_line(os.path.basename(path))
        image = _load(path, kind in {'', 'COLOR', 'GLOW'})
        seems = _seems(image)
        if kind == 'NORMAL' and seems != 'NORMAL':
            if seems == 'GREY':
                kind = 'HEIGHT'  # Many call the grey picture of a relief so.
            else:
                notes.append("{:s} is called a normal map, but it is an ordinary picture, so it is not used as one".format(name))
                kind = ''
        elif not kind and seems == 'NORMAL':
            kind = 'NORMAL'
        elif kind in {'METAL', 'ROUGHNESS', 'GLOSS', 'SHADE', 'HEIGHT', 'OPACITY'} and seems == 'COLOR':
            kind = ''  # "Rusty metal.jpg" is a picture of metal and not one that says where metal is.
        elif kind in {'ARM', 'MR'} and seems == 'GREY':
            kind = 'ROUGHNESS'  # It holds one thing and not several.
        image = _load(path, kind in {'', 'COLOR', 'GLOW'})
        if not kind:
            spare.append((path, image, seems))
            continue
        known = found.get(kind)
        if known is not None:
            words = [word.lower() for word in _words(path)]
            other = [word.lower() for word in _words(known.filepath)]
            better = image.size[0] > known.size[0] if kind != 'NORMAL' or ("dx" in "".join(words)) == ("dx" in "".join(other)) else "dx" in "".join(other)
            if better:
                found[kind] = image
                notes.append("{:s} was left out, {:s} says the same better".format(one_line(os.path.basename(known.filepath)), name))
            else:
                notes.append("{:s} was left out, there is one like it already".format(name))
            continue
        found[kind] = image
    for path, image, seems in spare:
        if 'COLOR' not in found and seems != 'NORMAL':
            found['COLOR'] = _load(path, True)
        else:
            notes.append("{:s} was not used: neither its name nor what is in it says what it is for".format(one_line(os.path.basename(path))))
    return found, notes


# -----------------------------------------------------------------------------
# Relief

def heights(pixels, width):
    """
    The heights in metres that a normal map was made of, for a picture that is ``width`` metres wide, and whether its green runs
    downwards. That is told from the map itself: the slopes of a real surface fit together only one way.
    """
    wanted = pixels * 2 - 1
    up = np.maximum(wanted[..., 2], 0.08)
    p, q = -wanted[..., 0] / up, -wanted[..., 1] / up
    p, q = p - p.mean(), q - q.mean()
    one, other = np.roll(p, -1, 0) - np.roll(p, 1, 0), np.roll(q, -1, 1) - np.roll(q, 1, 1)
    turned = float((one * other).sum()) < 0
    if turned:
        q = -q
    rows, columns = p.shape
    step = width / columns
    kx, ky = np.meshgrid(2 * np.pi * np.fft.fftfreq(columns, step), 2 * np.pi * np.fft.fftfreq(rows, step))
    square = kx ** 2 + ky ** 2
    square[0, 0] = 1
    waves = (-1j * kx * np.fft.fft2(p) - 1j * ky * np.fft.fft2(q)) / square
    waves[0, 0] = 0
    return np.real(np.fft.ifft2(waves)).astype(np.float32), turned


def _relief(image, width, is_normal):
    """``(picture of the heights from 0 to 1, how many metres that is, whether the green was turned)``."""
    source, made = image, None
    if max(image.size) > _LARGEST_RELIEF:
        source = made = image.copy()
        share = _LARGEST_RELIEF / max(image.size)
        source.scale(max(int(image.size[0] * share), 1), max(int(image.size[1] * share), 1))
    columns, rows = source.size
    pixels = np.empty(columns * rows * 4, np.float32)
    source.pixels.foreach_get(pixels)
    if made is not None:
        bpy.data.images.remove(made)
    pixels = pixels.reshape(rows, columns, 4)
    turned = False
    if is_normal:
        table, turned = heights(pixels[..., :3], width)
        low, high = float(table.min()), float(table.max())
        deep = high - low
        table = (table - low) / max(deep, 1e-12)
    else:
        table = pixels[..., 0]
        low, high = np.percentile(table, (0.5, 99.5))
        table, deep = np.clip((table - low) / max(high - low, 1e-6), 0, 1), width * 0.02  # Such a picture does not say how deep it is.
    name = os.path.splitext(image.name)[0] + " heights"
    relief = bpy.data.images.new(name, columns, rows, alpha=False, float_buffer=True)
    relief.colorspace_settings.name = 'Non-Color'
    full = np.ones((rows, columns, 4), np.float32)
    full[..., :3] = table[..., None]
    relief.pixels.foreach_set(full.ravel())
    relief.update()
    relief.pack()
    return relief, deep, turned


# -----------------------------------------------------------------------------
# Onto a thing

def _roundness(obj):
    """``(radius, x, y)`` in its own directions if a thing is round about its upright axis, or None."""
    mesh = obj.data
    if obj.type != 'MESH' or not mesh.polygons:
        return None
    count = len(mesh.polygons)
    normals, middles, areas = np.empty(count * 3, np.float32), np.empty(count * 3, np.float32), np.empty(count, np.float32)
    mesh.polygons.foreach_get("normal", normals)
    mesh.polygons.foreach_get("center", middles)
    mesh.polygons.foreach_get("area", areas)
    normals, middles = normals.reshape(-1, 3), middles.reshape(-1, 3)
    box = np.array([corner[:] for corner in obj.bound_box])
    centre = (box.min(axis=0) + box.max(axis=0)) / 2
    size = np.ptp(box, axis=0) * np.abs(np.array(obj.scale))
    if abs(size[0] - size[1]) > 0.03 * max(size[0], size[1]):
        return None
    side = np.linalg.norm(normals[:, :2], axis=1) > 0.5
    if areas[side].sum() < 0.35 * areas.sum() or side.sum() < 8:
        return None
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    out = middles[side, :2] - centre[:2]
    level = np.abs((out / np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None] * normals[side, :2] / np.maximum(np.linalg.norm(normals[side, :2], axis=1), 1e-9)[:, None]).sum(axis=1))
    facing = np.degrees(np.arctan2(normals[side, 1], normals[side, 0])).round(-1) % 360
    if np.average(level, weights=areas[side]) < 0.97 or len(np.unique(facing)) < 10:
        return None
    far = np.linalg.norm(points.reshape(-1, 3)[:, :2] - centre[:2], axis=1).max()
    return float(far * np.abs(np.array(obj.matrix_world.to_scale()))[:2].mean()), float(centre[0]), float(centre[1])


def _runs(image):
    """Which way the grain of a picture runs: 'ALONG' if up and down, 'ACROSS' if from side to side, '' if it has none."""
    pixels = _small(image)[:, :3].mean(axis=1)
    side = int(round(math.sqrt(len(pixels))))
    if side * side != len(pixels) or side < 32:
        return ''
    rows = pixels.reshape(side, side)
    sideways, upwards = np.abs(np.diff(rows, axis=1)).mean(), np.abs(np.diff(rows, axis=0)).mean()
    return 'ALONG' if sideways > 1.35 * upwards else 'ACROSS' if upwards > 1.35 * sideways else ''


def _by_the_board(w, obj, size, runs):
    """
    Boards are cut along the grain. What aratasi's own carpentry made knows the length of each of its parts, and the picture
    follows that; None if this is not such a thing.
    """
    if obj.type != 'MESH' or "grain" not in obj.data.attributes:
        return None
    long, wide, thick = w.node('ShaderNodeSeparateXYZ', ((0, w.node('ShaderNodeAttribute', attribute_name="grain").outputs["Vector"]),)).outputs
    # On each face of a board one of these two stays the same, so that together they go across it.
    across = w.math('ADD', wide, thick)
    place = w.node('ShaderNodeCombineXYZ', ((0, across), (1, long)) if runs == 'ALONG' else ((0, long), (1, across))).outputs[0]
    return [(w.vector('DIVIDE', place, (size[0], size[1], 1.0)), 1.0)]


def _sides(w, obj, size, turn, round_, runs=''):
    """Where on the picture each bit of the surface is, from every side it may be seen from: pairs of a place and how much that side counts."""
    if aging.skinned(obj):
        obj.add_rest_position_attribute = True
        own = w.node('ShaderNodeAttribute', attribute_name="rest_position").outputs["Vector"]
    else:
        own = w.node('ShaderNodeTexCoord').outputs["Object"]
    if round_:
        own = w.vector('SUBTRACT', own, (round_[1], round_[2], 0.0))
    # In metres also when the thing is made larger later.
    lengths = [w.node('ShaderNodeVectorMath', ((0, w.node('ShaderNodeVectorTransform', (("Vector", axis),), vector_type='VECTOR', convert_from='OBJECT', convert_to='WORLD').outputs[0]),),
                      operation='LENGTH').outputs["Value"] for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    metres = w.vector('MULTIPLY', own, w.node('ShaderNodeCombineXYZ', tuple(enumerate(lengths))).outputs[0])
    x, y, z = w.node('ShaderNodeSeparateXYZ', ((0, metres),)).outputs
    faces = w.node('ShaderNodeVectorTransform', (("Vector", w.node('ShaderNodeNewGeometry').outputs["Normal"]),), vector_type='NORMAL', convert_from='WORLD', convert_to='OBJECT').outputs[0]
    parts = w.node('ShaderNodeSeparateXYZ', ((0, w.vector('NORMALIZE', faces)),)).outputs
    sharp = [w.math('POWER', w.math('ABSOLUTE', part), 10.0) for part in parts]
    signs = [w.math('SUBTRACT', w.math('MULTIPLY', w.math('GREATER_THAN', part, 0.0), 2.0), 1.0) for part in parts]

    # The longest side of a thing is the way its boards are cut.
    long = -1
    if runs and not turn and not round_ and obj.type == 'MESH':
        extent = sorted((abs(v), i) for i, v in enumerate(obj.dimensions))
        long = extent[2][1] if extent[2][0] > 1.25 * extent[1][0] else -1

    def flat(across, along, axes=None):
        if axes is not None and long in axes and (axes[1] == long) != (runs == 'ALONG'):
            across, along = along, across
        place = w.node('ShaderNodeCombineXYZ', ((0, across), (1, along))).outputs[0]
        if turn:
            place = w.node('ShaderNodeVectorRotate', (("Vector", place), ("Angle", -math.radians(turn))), rotation_type='Z_AXIS').outputs[0]
        return place

    def scaled(place):
        return w.vector('DIVIDE', place, (size[0], size[1], 1.0))
    top = scaled(flat(w.math('MULTIPLY', x, signs[2]), y, (0, 1)))
    if round_:
        # As often around as fits without a seam.
        quarter = round(turn / 90) % 2 if turn else 0
        around = 2 * math.pi * round_[0]
        whole = max(round(around / size[1 if quarter else 0]), 1)
        angle = w.math('MULTIPLY', w.math('ARCTAN2', x, w.math('MULTIPLY', y, -1.0)), whole * size[1 if quarter else 0] / (2 * math.pi))
        above = w.ramp(w.math('ABSOLUTE', parts[2]), 0.74, 0.86)
        return [(scaled(flat(angle, z)), w.math('SUBTRACT', 1.0, above)), (top, above)]
    whole = w.math('ADD', w.math('ADD', sharp[0], sharp[1]), sharp[2])
    shares = [w.math('DIVIDE', part, whole) for part in sharp]
    sides = [(scaled(flat(w.math('MULTIPLY', y, signs[0]), z, (1, 2))), shares[0]), (scaled(flat(w.math('MULTIPLY', w.math('MULTIPLY', x, signs[1]), -1.0), z, (0, 2))), shares[1]), (top, shares[2])]
    return sides


def _seen(w, image, sides):
    """The colour of a picture on the surface."""
    total = None
    for place, share in sides:
        node = w.node('ShaderNodeTexImage', (("Vector", place),))
        node.image, node.hide = image, True
        part = w.node('ShaderNodeVectorMath', ((0, node.outputs["Color"]), ("Scale", share)), operation='SCALE').outputs[0]
        total = part if total is None else w.vector('ADD', total, part)
    return total


def _made(obj, pictures, size, turn, relief, round_, color, rough):
    first = pictures.get('COLOR') or next(iter(pictures.values()))
    name = " ".join(word for word in _words(first.filepath or first.name) if word.lower() not in _BY_WORD and word.lower() not in _NO_NAME) or "Pictures"
    material, w, shader = weave.material(name[:50].strip().capitalize(), (0.5, 0.5, 0.5))
    tree, told = w.tree, {}
    if 'COLOR' in pictures:
        pixels = _small(pictures['COLOR'])[:, :3]
        material.diffuse_color = (*(float(v) ** 2.2 for v in pixels.mean(axis=0)), 1.0)
    else:
        material.diffuse_color = (*color, 1.0)
    runs = _runs(pictures['COLOR']) if 'COLOR' in pictures and not turn else ''
    sides = _by_the_board(w, obj, size, runs) if runs and not round_ else None
    sides = sides or _sides(w, obj, size, turn, round_, runs)

    def number(kind, channel=0):
        return w.node('ShaderNodeSeparateColor', ((0, _seen(w, pictures[kind], sides)),)).outputs[channel]
    packed = 'ARM' if 'ARM' in pictures else 'MR' if 'MR' in pictures else ''
    parts = w.node('ShaderNodeSeparateColor', ((0, _seen(w, pictures[packed], sides)),)).outputs if packed else None
    seen = _seen(w, pictures['COLOR'], sides) if 'COLOR' in pictures else None
    shade = number('SHADE') if 'SHADE' in pictures else parts[0] if packed == 'ARM' else None
    if shade is not None:  # Light is worked out from the shape, and only what is too fine for that comes from here.
        less = w.math('ADD', 0.4, w.math('MULTIPLY', shade, 0.6))
        seen = w.node('ShaderNodeVectorMath', ((0, seen if seen is not None else color), ("Scale", less)), operation='SCALE').outputs[0]
    if seen is not None:
        tree.links.new(seen, shader.inputs["Base Color"])
    else:
        shader.inputs["Base Color"].default_value = (*color, 1.0)
    if 'ROUGHNESS' in pictures or 'GLOSS' in pictures:
        value = number('ROUGHNESS') if 'ROUGHNESS' in pictures else w.math('SUBTRACT', 1.0, number('GLOSS'))
        tree.links.new(value, shader.inputs["Roughness"])
    elif packed:
        tree.links.new(parts[1], shader.inputs["Roughness"])
    else:
        shader.inputs["Roughness"].default_value = rough
    if 'METAL' in pictures or packed:
        tree.links.new(number('METAL') if 'METAL' in pictures else parts[2], shader.inputs["Metallic"])
    if 'SPECULAR' in pictures and 'METAL' not in pictures and not packed:
        tree.links.new(number('SPECULAR'), shader.inputs["Specular IOR Level"])
    if 'GLOW' in pictures:
        tree.links.new(_seen(w, pictures['GLOW'], sides), shader.inputs["Emission Color"])
        shader.inputs["Emission Strength"].default_value = 2.0
    if 'OPACITY' in pictures:
        tree.links.new(number('OPACITY'), shader.inputs["Alpha"])
    kind = 'NORMAL' if 'NORMAL' in pictures else 'HEIGHT' if 'HEIGHT' in pictures else ''
    if kind and relief > 0:
        picture, deep, turned = _relief(pictures[kind], size[0], kind == 'NORMAL')
        height = w.math('MULTIPLY', w.node('ShaderNodeSeparateColor', ((0, _seen(w, picture, sides)),)).outputs[0], deep * relief)
        tree.links.new(w.out('ShaderNodeBump', (("Strength", 1.0), ("Distance", 1.0), ("Height", height))), shader.inputs["Normal"])
        told["deep"], told["turned"] = deep * relief, turned
    return material, told


def _tinted(material, color):
    """Give a photographed surface another colour and keep what is light and dark in it."""
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    if not shader.inputs["Base Color"].links:
        return
    seen, wanted, usual = shader.inputs["Base Color"].links[0].from_socket, materials.hex_color(color)[:3], material.diffuse_color[:3]
    grey = tree.nodes.new('ShaderNodeRGBToBW')
    tree.links.new(seen, grey.inputs[0])
    bright = max(0.2126 * usual[0] + 0.7152 * usual[1] + 0.0722 * usual[2], 0.02)
    mixed = tree.nodes.new('ShaderNodeVectorMath')
    mixed.operation = 'SCALE'
    mixed.inputs[0].default_value = [c / bright for c in wanted]
    tree.links.new(grey.outputs[0], mixed.inputs["Scale"])
    tree.links.new(mixed.outputs[0], shader.inputs["Base Color"])
    material.diffuse_color = (*wanted, 1.0)


# -----------------------------------------------------------------------------
# The tool

def _paths(args):
    """The pictures that are meant: attached to the conversation, or in the project."""
    given = args.get("files") or []
    if not given:
        raise ToolError("give files: names or numbers of attached pictures, or names from list_files; the name of a folder means all pictures in it")
    found = []
    for text in given:
        path = files._attached(text)
        if not path:
            entry = files._entry(text)
            if entry.kind == 'FOLDER':
                inside = [e.path for e in project.everything() if e.kind == 'PICTURE' and os.path.dirname(e.path) == entry.path]
                if not inside:
                    raise ToolError("there is no picture directly in the folder {!r}".format(one_line(text)))
                found += [p for p in inside if p not in found]
                continue
            path = entry.path
        if project.kind_of(path) != 'PICTURE':
            raise ToolError("{:s} is no picture".format(one_line(os.path.basename(path))))
        if path not in found:
            found.append(path)
    if len(found) > 16:
        raise ToolError("these are {:d} pictures; a set has up to about eight. Name the ones that belong together".format(len(found)))
    return found


def asks(args):
    """Whether using these pictures needs a yes: not if the person attached them or pointed at them, or at their folder, in this request."""
    for text in args.get("files") or () if isinstance(args.get("files"), (list, tuple)) else ():
        if files._attached(text):
            continue
        entry = project.find_file(text)
        if entry is not None and entry.path not in desk.now().pointed:
            return True
    return False


def use_textures(args, *, paths=None, title="", tint=None):
    """The tool ``use_textures``. With ``paths`` it lays on those pictures, which are known, under the name ``title``; ``tint`` colours them."""
    objects = [find(name) for name in args["names"]]
    for obj in objects:
        if obj.data is None or not hasattr(obj.data, "materials"):
            raise ToolError("{:s} cannot have a material".format(one_line(obj.name)))
    width = args.get("size")
    if width is not None and not width > 0:
        raise ToolError("size is how wide the picture is in reality, in metres")
    relief = float(np.clip(args.get("relief", 100), 0, 400)) / 100
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    pictures, notes = sort_out(paths if paths is not None else _paths(args))
    if not pictures or set(pictures) <= {'NORMAL', 'HEIGHT', 'SHADE'} and "color" not in args and 'COLOR' not in pictures:
        raise ToolError("among these is no picture with the colour ({:s}). Add it, or give color".format(", ".join("{:s}: {:s}".format(one_line(os.path.basename(i.filepath)), _SAID[k]) for k, i in pictures.items()) or "nothing"))
    largest = max(max(obj.dimensions) for obj in objects)
    guessed = width is None
    if guessed:
        width = 1.0 if largest >= 1 else float("{:.2g}".format(max(largest, 1e-4)))
    any_ = pictures.get('COLOR') or next(iter(pictures.values()))
    size = float(width), float(width) * any_.size[1] / any_.size[0]
    turn, color = float(args.get("turn", 0)), tuple(materials.hex_color(args.get("color") or "#8C8C8C")[:3])
    kept, made, shapes, told = aging.keep(objects), {}, [], {}
    for obj in objects:
        round_ = _roundness(obj) if args.get("around", True) else None
        # A material can be shared by things that lie alike.
        lies = tuple(int(i) for i in np.argsort(np.array(obj.dimensions)))
        key = (round(round_[0], 5), round(round_[1], 5), round(round_[2], 5)) if round_ else (
            aging.skinned(obj), obj.type == 'MESH' and "grain" in obj.data.attributes, lies)
        if key not in made:
            made[key], said = _made(obj, pictures, size, turn, relief, round_, color, 0.6)
            told.update(said)
            made[key][_SET] = ", ".join(sorted(pictures))
            made[key]["aratasi_laid"] = size[0]
            if title:
                made[key].name = title[:50]
            if tint:
                _tinted(made[key], tint)
        materials.assign(obj, made[key])
        if round_:
            shapes.append(one_line(obj.name))
    text = "{:s} on {:s}: {:s}".format(next(iter(made.values())).name, ", ".join(one_line(o.name) for o in objects[:12]),
                                       "; ".join("{:s} is the {:s}".format(one_line(os.path.basename(i.filepath) or i.name), _SAID[k]) for k, i in pictures.items()))
    text += ". One picture is {:.3g} x {:.3g} m on the surface".format(*size)
    if guessed:
        text += ", which is a guess: call it again with size, the width in reality of what the picture shows, if that is not right"
    if told.get("deep"):
        text += ". The relief is {:.2g} mm deep".format(told["deep"] * 1000)
        if told["turned"]:
            text += "; its green ran downwards (DirectX), which was put right"
    if shapes:
        text += ". It runs around {:s} without a seam".format(", ".join(shapes[:8]))
    if 'COLOR' in pictures and 'ROUGHNESS' not in pictures and 'GLOSS' not in pictures and 'ARM' not in pictures and 'MR' not in pictures:
        text += ". None says how rough it is, so it is 0.6 everywhere"
    again = aging.again(kept)
    return ". ".join([text, *notes[:4], *([again] if again else [])])
