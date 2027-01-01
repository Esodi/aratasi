# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
A human figure to begin from: an adult of any age, build and origin with a face of their own, standing with the arms a little away from
the body, facing -Y, as one closed skin with eyes.

The body comes from human.py. Here it becomes an object, and the landmarks tell where everything is, for whoever goes on from there.

Lengths are in metres for a height of 1.75 m, for the figure's left side (+X), and are scaled.
"""

import zlib

import bpy
import numpy as np
from mathutils import Vector

from . import details, human, likeness, wardrobe, years
from .base import ToolError, one_line

LANDMARKS = "aratasi_landmarks"


def _eyeball(name, radius, color):
    """A ball with an iris and a pupil towards -Y, under a clear, wet surface."""
    material = bpy.data.materials.new(name + " eye")
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    where, apart, away = (tree.nodes.new(kind) for kind in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeVectorMath"))
    flat, front, ramp = (tree.nodes.new(kind) for kind in ("ShaderNodeCombineXYZ", "ShaderNodeMath", "ShaderNodeValToRGB"))
    away.operation, front.operation = 'LENGTH', 'MULTIPLY_ADD'
    front.inputs[1].default_value, front.inputs[2].default_value = 0.5 / radius, 0.0
    link = tree.links.new
    link(where.outputs["Object"], apart.inputs[0])
    link(apart.outputs["X"], flat.inputs["X"])
    link(apart.outputs["Z"], flat.inputs["Z"])
    link(flat.outputs[0], away.inputs[0])
    link(away.outputs["Value"], front.inputs[0])
    link(front.outputs[0], ramp.inputs["Fac"])
    dark = [v * 0.25 for v in color]
    stops = [(0.0, (0.004, 0.004, 0.004)), (0.1, (0.004, 0.004, 0.004)), (0.116, [v * 1.7 for v in color]), (0.19, color),
             (0.23, dark), (0.268, (0.60, 0.55, 0.51)), (0.36, (0.58, 0.49, 0.44)), (0.5, (0.5, 0.3, 0.25))]  # The white is never white.
    band = ramp.color_ramp
    while len(band.elements) < len(stops):
        band.elements.new(1.0)
    for element, (place, shade) in zip(band.elements, stops):
        element.position = place
        element.color = (*[min(v, 1.0) for v in shade], 1.0)
    new, _link = details._nodes(tree)
    # Fine threads from the pupil outwards, no two alike.
    way, spread = new("VectorMath", operation='NORMALIZE'), new("VectorMath", operation='MULTIPLY_ADD')
    link(flat.outputs[0], way.inputs[0])
    link(way.outputs[0], spread.inputs[0])
    spread.inputs[1].default_value = (7.0, 0.0, 7.0)
    along = new("CombineXYZ")
    link(front.outputs[0], along.inputs["Y"])
    longer = new("VectorMath", operation='SCALE', in_Scale=9.0)
    link(along.outputs[0], longer.inputs[0])
    link(longer.outputs[0], spread.inputs[2])
    threads, light = new("TexNoise", in_Scale=2.2, in_Detail=4.0), new("MapRange", in_From_Min=0.34, in_From_Max=0.66, in_To_Min=0.45, in_To_Max=1.6)
    link(spread.outputs[0], threads.inputs["Vector"])
    link(threads.outputs[0], light.inputs["Value"])
    inside = new("MapRange", in_From_Min=0.255, in_From_Max=0.225, in_To_Min=0.0, in_To_Max=1.0)
    link(front.outputs[0], inside.inputs["Value"])
    iris = new("Mix", data_type='RGBA', blend_type='MULTIPLY')
    link(inside.outputs[0], iris.inputs[0])
    link(ramp.outputs["Color"], iris.inputs[6])
    link(light.outputs[0], iris.inputs[7])
    # Small veins, more of them towards the corners.
    wander, moved = new("TexNoise", in_Scale=260.0, in_Detail=2.0), new("VectorMath", operation='MULTIPLY_ADD')
    link(where.outputs["Object"], wander.inputs["Vector"])
    link(wander.outputs[1], moved.inputs[0])
    moved.inputs[1].default_value = (0.004,) * 3
    link(where.outputs["Object"], moved.inputs[2])
    veins, thin = new("TexVoronoi", feature='DISTANCE_TO_EDGE', in_Scale=260.0), new("MapRange", in_From_Min=0.0, in_From_Max=0.035, in_To_Min=0.5, in_To_Max=0.0)
    link(moved.outputs[0], veins.inputs["Vector"])
    link(veins.outputs["Distance"], thin.inputs["Value"])
    outer, share = new("MapRange", in_From_Min=0.29, in_From_Max=0.46), new("Math", operation='MULTIPLY')
    link(front.outputs[0], outer.inputs["Value"])
    link(thin.outputs[0], share.inputs[0])
    link(outer.outputs[0], share.inputs[1])
    red = new("Mix", data_type='RGBA')
    red.inputs[7].default_value = (0.42, 0.09, 0.07, 1)
    link(share.outputs[0], red.inputs[0])
    link(iris.outputs[2], red.inputs[6])
    link(red.outputs[2], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.25
    shader.inputs["Coat Weight"].default_value = 1.0
    shader.inputs["Coat Roughness"].default_value = 0.02
    return material


def animal_eye(name, radius, color, pupil="ROUND", big=1.7):
    """An eye that shows more iris than a person's, ``big`` times as much. The pupil is ROUND, or a slit: SLIT upright (cats), WIDE lying (horses, goats)."""
    material = _eyeball(name, radius, color)
    tree = material.node_tree
    new, link = details._nodes(tree)
    front = next(node for node in tree.nodes if node.type == 'MATH' and node.operation == 'MULTIPLY_ADD')
    front.inputs[1].default_value /= big
    if pupil == "ROUND":
        return material
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    band = next(node for node in tree.nodes if node.type == 'VALTORGB').color_ramp
    for element in list(band.elements)[:2]:
        element.color = (*[min(v * 1.7, 1.0) for v in color], 1.0)
    where, thin, far = new("TexCoord"), new("VectorMath", operation='MULTIPLY'), new("VectorMath", operation='LENGTH')
    r = radius * big
    thin.inputs[1].default_value = (1 / (0.075 * r), 0, 1 / (0.36 * r)) if pupil == "SLIT" else (1 / (0.34 * r), 0, 1 / (0.14 * r))
    link(where.outputs["Object"], thin.inputs[0])
    link(thin.outputs[0], far.inputs[0])
    edge, dark = new("MapRange", in_From_Min=0.92, in_From_Max=1.04), new("Mix", data_type='RGBA')
    link(far.outputs["Value"], edge.inputs["Value"])
    was = shader.inputs["Base Color"].links[0].from_socket
    link(edge.outputs[0], dark.inputs[0])
    dark.inputs[6].default_value = (0.004, 0.004, 0.004, 1)
    link(was, dark.inputs[7])
    link(dark.outputs[2], shader.inputs["Base Color"])
    return material


def _net(name, points):
    """The skin as a mesh, with every face of the coarse net made into sixteen."""
    kept = human.pack()
    coarse = bpy.data.meshes.new(name)
    coarse.from_pydata(points, [], kept.faces)
    coarse.uv_layers.new(name="UVMap").data.foreach_set("uv", kept.uv[kept.uv_corner].ravel())
    coarse.attributes.new(human.LIPS, 'FLOAT', 'POINT').data.foreach_set("value", human.lips())
    coarse.shade_smooth()
    obj = bpy.data.objects.new(name, coarse)
    bpy.context.scene.collection.objects.link(obj)
    try:
        finer = obj.modifiers.new("Finer", 'SUBSURF')
        finer.levels = finer.render_levels = 2
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(coarse)
    mesh.name = name
    return mesh


def _stands_in(place, height):
    """The name of what already is where a figure is to stand, or \"\". Floors and ceilings are not in its way."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for x, y in ((0, 0), (0.06, 0), (-0.06, 0), (0, 0.06), (0, -0.06)):
        hit, _at, _n, _i, thing, _m = bpy.context.scene.ray_cast(depsgraph, place + Vector((x, y, 0.95)) * height, Vector((0, 0, -1)), distance=0.85 * height)
        if hit:
            return thing.original.name
    return ""


def add_person(args):
    """The tool ``add_person``."""
    height = args.get("height", 1.75 if args.get("kind", "MAN") == 'MAN' else 1.63)
    if not 1.3 <= height <= 2.3:
        raise ToolError("the height of an adult is between 1.3 and 2.3 metres")
    name = args.get("name") or "Person"
    if bpy.context.scene.objects.get(name) is not None:
        raise ToolError("there already is an object called {!r}".format(name))
    inside = _stands_in(Vector(args.get("location", (0, 0, 0))), height)
    kind, build, age, origin = args.get("kind", "MAN"), args.get("build", "AVERAGE"), int(args.get("age", 30)), args.get("origin", "MIXED")
    if not 18 <= age <= 100:
        raise ToolError("a figure is an adult: age is between 18 and 100")
    face = int(args["face"]) if "face" in args else zlib.crc32(name.encode("utf-8")) % 99991 + 1
    points, usual, joints, usually = human.person(kind, build, age, origin, face)
    shape = likeness.apart(points, usual, joints["eye"] - usually["eye"])
    points = human.finished(shape.back(points))
    mesh = _net(name, points)
    skin = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", skin)
    skin = skin.reshape(-1, 3).astype(float)
    skin[:, 2] -= skin[:, 2].min()
    fit = height / float(shape.there(skin[skin[:, 2] > 1.7])[:, 2].max())  # The top of the head is at the height asked for, to the hair's breadth.
    mesh.vertices.foreach_set("co", (skin * fit).astype(np.float32).ravel())
    mesh.update()
    found = human.marks(skin, joints)
    body = bpy.data.objects.new(name, mesh)
    body.location = args.get("location", (0, 0, 0))
    collection = bpy.context.scene.collection
    collection.objects.link(body)
    names = [body.name]
    for side, word in ((1, "left"), (-1, "right")):
        called = "{:s} {:s} eye".format(name, word)
        ball = bpy.data.meshes.new(called)
        import bmesh
        form = bmesh.new()
        bmesh.ops.create_uvsphere(form, u_segments=64, v_segments=32, radius=human.BALL * fit)
        form.to_mesh(ball)
        form.free()
        ball.shade_smooth()
        eye = bpy.data.objects.new(called, ball)  # Not as the mesh is called: one of an earlier figure may still have that name.
        eye.parent = body
        eye.location = human.EYE * (side, 1, 1) * fit
        collection.objects.link(eye)
        names.append(eye.name)
    iris = _eyeball(name, human.BALL * fit, details._color(args["eye_color"]) if "eye_color" in args else (0.13, 0.07, 0.03))
    for word in names[1:]:
        bpy.data.objects[word].data.materials.append(iris)
    marks = {word: [round(float(v) * fit, 4) for v in place] for word, place in found.items()}
    body[LANDMARKS] = marks
    body["aratasi_scale"] = fit
    body["aratasi_kind"] = kind
    body["aratasi_age"] = age
    years.born_as(body, build, origin, face)
    body[human.NET] = len(mesh.vertices)
    likeness.born(body, shape)
    marks = {word: [round(float(v), 4) for v in place] for word, place in body[LANDMARKS].items()}
    if "skin_color" in args:
        details.add_skin({"name": body.name, "color": args["skin_color"]})
    for item in wardrobe.USUAL:  # A figure is never without clothes.
        names.append(wardrobe.put_on(body, item).name)
    bpy.context.view_layer.update()
    base = body.matrix_world.translation
    return "made {:s}, an adult {:s} {:g} m tall, {:d} years old, as one closed skin of {:d} points, with {:s} and {:s}. It wears a plain T-shirt and " \
        "trousers (other clothes: dress), has no hair yet, and is standing with the arms a little away from the body, facing -Y. Its face is number {:d}: another number is another person. Landmarks (x, y, z), those off the " \
        "middle for its left side, the right side has -x:\n{:s}".format(
            one_line(body.name), kind.lower(), height, age, len(mesh.vertices), one_line(names[1]), one_line(names[2]), face,
            "\n".join("- {:s}: {!s}".format(word, [round(v + b, 4) for v, b in zip(place, base)]) for word, place in marks.items())) + (
                "\nWARNING: {:s} stands where {:s} is. Move the figure to a free place with update_object, before it acts".format(one_line(body.name), one_line(inside)) if inside else "")
