# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Many small things that fly: sparks, embers, chips, dust, and the motes of magic. Where each of them is follows from the time
alone, so every frame is right at once, nothing has to be worked out beforehand, and nothing has to be stored.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import lighting, weave

TAG = "aratasi_effect"  # On whatever belongs to an effect: the name of the effect.
AGE, CHANCE = "aratasi_age", "aratasi_chance"  # On every one of them: how much of its life is over, and a number of its own.


def rate():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def mark(obj, title):
    """An object that belongs to an effect. It is not counted when the scene is framed or lit."""
    obj[TAG] = title
    obj[lighting.AROUND] = True
    return obj


def folder():
    """The folder in the scene that holds all effects, so that they do not stand among the things of the person."""
    scene = bpy.context.scene
    known = next((c for c in scene.collection.children if c.get(TAG) == ""), None)
    if known is None:
        known = bpy.data.collections.new("Effects")
        known[TAG] = ""
        scene.collection.children.link(known)
    return known


def tidy():
    """Take the folder away when nothing is left in it."""
    for known in [c for c in bpy.context.scene.collection.children if c.get(TAG) == "" and not c.objects and not c.children]:
        bpy.data.collections.remove(known)


def put(name, data, title):
    obj = bpy.data.objects.new(name, data)
    folder().objects.link(obj)
    return mark(obj, title)


def glowing(name, colors, strength, *, twinkle=False):
    """A material that shines by itself, going through ``colors`` while one of the small things gets older."""
    material, w, shader = weave.material(name, colors[0])
    tree = material.node_tree
    tree.nodes.remove(shader)
    age = w.node('ShaderNodeAttribute', attribute_name=AGE, attribute_type='INSTANCER').outputs["Fac"]
    ramp = w.node('ShaderNodeValToRGB', ((0, age),))
    marks = ramp.color_ramp.elements
    marks[0].position, marks[0].color = 0.0, (*colors[0], 1)
    marks[1].position, marks[1].color = 1.0, (*colors[-1], 1)
    for i, color in enumerate(colors[1:-1]):
        marks.new((i + 1) / (len(colors) - 1)).color = (*color, 1)
    much = w.math('MULTIPLY', w.math('POWER', w.math('MAXIMUM', w.math('SUBTRACT', 1.0, age), 0.0), 0.7), strength)
    if twinkle:
        own = w.node('ShaderNodeAttribute', attribute_name=CHANCE, attribute_type='INSTANCER').outputs["Fac"]
        beat = w.math('SINE', w.math('MULTIPLY', w.math('ADD', w.math('MULTIPLY', age, 9.0), own), 6.2832))
        much = w.math('MULTIPLY', much, w.math('ADD', 0.62, w.math('MULTIPLY', beat, 0.38)))
    light = w.node('ShaderNodeEmission', (("Color", ramp.outputs[0]), ("Strength", much)))
    out = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    tree.links.new(light.outputs[0], out.inputs["Surface"])
    return material


def _path_mesh(name, places):
    """Where something is at every frame, as points that the nodes can look up."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(p) for p in places], [], [])
    return mesh


def _basis(axis):
    axis = Vector(axis).normalized() if Vector(axis).length > 1e-9 else Vector((0, 0, 1))
    side = axis.orthogonal().normalized()
    return side, axis.cross(side), axis


def burst(title, name, at, first, *, count, life, material, size, speed=1.0, axis=(0, 0, 1), cone=180.0, gravity=9.81, drag=0.0, lasts=0.0, spread=0.0, streak=0.0,
          floor=None, mode='FLY', reach=1.0, tall=1.0, turns=1.0, shape='BALL', seed=1, places=None, inherit=0.0, stop=None, sources=None):
    """
    ``count`` small things from ``at`` on, beginning at frame ``first`` and coming out for ``lasts`` seconds, over and over if they
    live shorter than that. ``mode``: FLY as thrown things do, SWIRL up around ``at`` within ``reach`` and ``tall``, GATHER into
    ``at`` from ``reach``, DRIFT with small winds. ``places`` is where the source is at every frame from ``first`` on.
    ``sources`` are points and the second at which one flies off from each of them, instead of ``at``, ``count`` and ``lasts``.
    """
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.is_modifier = True
    tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    w = weave.Weave(tree)
    obj = put(name, bpy.data.meshes.new(name) if sources is None else _path_mesh(name, sources[0]), title)

    def chance(number, low=0.0, high=1.0):
        return w.out('FunctionNodeRandomValue', (("Min", low), ("Max", high), ("Seed", seed * 31 + number)), data_type='FLOAT')

    now = w.math('SUBTRACT', w.node('GeometryNodeInputSceneTime').outputs["Seconds"], first / rate())
    lives = w.math('MULTIPLY', chance(1, 0.55, 1.0), life)
    birth = w.math('MULTIPLY', chance(2), lasts)
    if sources is not None:
        lasts = 0.0
        obj.data.attributes.new("aratasi_birth", 'FLOAT', 'POINT').data.foreach_set("value", np.asarray(sources[1], np.float32))
        birth = w.out('GeometryNodeInputNamedAttribute', (("Name", "aratasi_birth"),), data_type='FLOAT')
    if lasts > life * 1.5:  # The same ones come again: enough of them are in the air at any time.
        round_ = w.math('FLOOR', w.math('DIVIDE', w.math('SUBTRACT', now, w.math('MULTIPLY', chance(2), lives)), lives))
        birth = w.math('ADD', w.math('MULTIPLY', round_, lives), w.math('MULTIPLY', chance(2), lives))
        other = w.math('MULTIPLY', round_, 17.0)
    else:
        other = None
    age = w.math('SUBTRACT', now, birth)
    share = w.math('DIVIDE', age, lives)

    def again(number, low=0.0, high=1.0):
        """A chance that is another one each time the same thing comes again."""
        if other is None:
            return chance(number, low, high)
        noise = w.node('ShaderNodeTexWhiteNoise', ((1, w.math('ADD', w.math('ADD', w.node('GeometryNodeInputIndex').outputs[0], other), number * 1009.0 + seed)),), noise_dimensions='1D').outputs[0]
        return w.math('ADD', w.math('MULTIPLY', noise, high - low), low)

    if places is not None:
        track = put(name + " way", _path_mesh(name + " way", places), title)
        track.hide_render = track.hide_viewport = True
        found = w.node('GeometryNodeObjectInfo', ((0, track),), transform_space='ORIGINAL').outputs["Geometry"]
        step = w.math('MINIMUM', w.math('MAXIMUM', w.math('MULTIPLY', birth, rate()), 0.0), float(len(places) - 1))
        where = w.node('GeometryNodeInputPosition').outputs[0]

        def looked_up(number):
            node = w.node('GeometryNodeSampleIndex', data_type='FLOAT_VECTOR', domain='POINT', clamp=True)
            tree.links.new(found, node.inputs["Geometry"])
            tree.links.new(where, next(s for s in node.inputs if s.enabled and s.name == "Value"))
            tree.links.new(number, node.inputs["Index"])
            return node.outputs[0]
        whole = w.math('FLOOR', step)
        a, b = looked_up(whole), looked_up(w.math('ADD', whole, 1.0))
        start = w.vector('ADD', a, w.scaled(w.vector('SUBTRACT', b, a), w.math('SUBTRACT', step, whole)))
        carried = w.scaled(w.vector('SUBTRACT', b, a), rate() * inherit)
    else:
        start, carried = tuple(at) if sources is None else w.node('GeometryNodeInputPosition').outputs[0], None
    side, over, ahead = _basis(axis)
    turn = again(3, 0.0, 2 * math.pi)
    high = again(4, math.cos(math.radians(min(cone, 180.0))), 1.0)
    flat = w.math('SQRT', w.math('MAXIMUM', w.math('SUBTRACT', 1.0, w.math('MULTIPLY', high, high)), 0.0))
    way = w.vector('ADD', w.vector('ADD', w.scaled(tuple(side), w.math('MULTIPLY', w.math('COSINE', turn), flat)), w.scaled(tuple(over), w.math('MULTIPLY', w.math('SINE', turn), flat))),
                   w.scaled(tuple(ahead), high))
    velocity = None
    late = w.math('MAXIMUM', age, 0.0)
    if spread:
        start = w.vector('ADD', start, w.scaled(way, w.math('MULTIPLY', w.math('POWER', again(5), 0.4), spread)))
    if mode in {'FLY', 'DRIFT'}:
        thrown = w.scaled(way, w.math('MULTIPLY', w.math('POWER', again(6, 0.05, 1.0), 0.6), speed))
        if carried is not None:
            thrown = w.vector('ADD', thrown, carried)
        if drag > 0:
            slow = w.math('EXPONENT', w.math('MULTIPLY', late, -drag))
            gone = w.math('DIVIDE', w.math('SUBTRACT', 1.0, slow), drag)
            place = w.vector('ADD', start, w.scaled(thrown, gone))
            fall = w.math('MULTIPLY', w.math('SUBTRACT', late, gone), -gravity / drag)
            velocity = w.vector('ADD', w.scaled(thrown, slow), w.out('ShaderNodeCombineXYZ', ((2, w.math('MULTIPLY', w.math('SUBTRACT', 1.0, slow), -gravity / drag)),)))
        else:
            place = w.vector('ADD', start, w.scaled(thrown, late))
            fall = w.math('MULTIPLY', w.math('MULTIPLY', late, late), -gravity / 2)
            velocity = w.vector('ADD', thrown, w.out('ShaderNodeCombineXYZ', ((2, w.math('MULTIPLY', late, -gravity)),)))
        place = w.vector('ADD', place, w.out('ShaderNodeCombineXYZ', ((2, fall),)))
        if mode == 'DRIFT':
            air = w.node('ShaderNodeTexNoise', (("Vector", w.vector('ADD', w.scaled(place, 1 / max(reach, 1e-6)), w.out('ShaderNodeCombineXYZ', ((2, w.math('MULTIPLY', now, 0.35)),)))), ("Scale", 1.3), ("Detail", 2.0))).outputs["Color"]
            place = w.vector('ADD', place, w.scaled(w.vector('SUBTRACT', air, (0.5, 0.5, 0.5)), w.math('MULTIPLY', w.math('MINIMUM', share, 1.0), reach * 1.1)))
    elif mode == 'SWIRL':
        rises = w.math('MULTIPLY', share, tall)
        around = w.math('ADD', turn, w.math('MULTIPLY', share, 2 * math.pi * turns))
        wide = w.math('MULTIPLY', w.math('MULTIPLY', again(7, 0.72, 1.12), reach), w.math('SUBTRACT', 1.12, w.math('MULTIPLY', share, 0.45)))
        ring = w.out('ShaderNodeCombineXYZ', ((0, w.math('MULTIPLY', w.math('COSINE', around), wide)), (1, w.math('MULTIPLY', w.math('SINE', around), wide)),
                                              (2, w.math('ADD', rises, again(8, -0.08 * tall, 0.08 * tall)))))
        place = w.vector('ADD', start, ring)
    else:  # GATHER
        left = w.math('SUBTRACT', 1.0, w.math('MINIMUM', share, 1.0))
        place = w.vector('ADD', start, w.scaled(way, w.math('MULTIPLY', w.math('POWER', left, 1.6), w.math('MULTIPLY', again(7, 0.6, 1.0), reach))))
        velocity = w.scaled(way, -reach / max(life, 1e-3))
    if floor is not None:
        height = w.node('ShaderNodeSeparateXYZ', ((0, place),)).outputs
        lies = w.math('LESS_THAN', height[2], floor + size)
        place = w.out('ShaderNodeCombineXYZ', ((0, height[0]), (1, height[1]), (2, w.math('MAXIMUM', height[2], floor + size * 0.5))))
        if velocity is not None:
            velocity = w.scaled(velocity, w.math('SUBTRACT', 1.0, w.math('MULTIPLY', lies, 0.97)))
    if sources is None:
        points = w.node('GeometryNodePoints', ((0, int(count)), (1, place))).outputs[0]
    else:
        tree.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        points = w.node('NodeGroupInput').outputs[0]
    for key, value in ((AGE, w.math('MINIMUM', w.math('MAXIMUM', share, 0.0), 1.0)), (CHANCE, chance(9))):
        kept = w.node('GeometryNodeStoreNamedAttribute', ((0, points),), data_type='FLOAT', domain='POINT')
        next(s for s in kept.inputs if s.name == "Name").default_value = key
        tree.links.new(value, next(s for s in kept.inputs if s.enabled and s.name == "Value"))
        points = kept.outputs[0]
    if sources is not None:
        points = w.node('GeometryNodeSetPosition', (("Geometry", points), ("Position", place))).outputs[0]
    if shape == 'SHARD':
        body = w.node('GeometryNodeMeshCone', (("Vertices", 3), ("Radius Top", size * 0.35), ("Radius Bottom", size), ("Depth", size * 0.6))).outputs[0]
    elif shape == 'STAR':
        body = w.node('GeometryNodeMeshIcoSphere', ((0, size), (1, 1))).outputs[0]
    else:
        body = w.node('GeometryNodeMeshIcoSphere', ((0, size), (1, 2 if size > 0.02 else 1))).outputs[0]
    body = w.node('GeometryNodeSetMaterial', (("Geometry", body), ("Material", material))).outputs[0]
    fresh = w.math('MULTIPLY', w.math('GREATER_THAN', age, 0.0), w.math('LESS_THAN', share, 1.0))
    if other is not None:
        fresh = w.math('MULTIPLY', fresh, w.math('GREATER_THAN', birth, 0.0))
        fresh = w.math('MULTIPLY', fresh, w.math('LESS_THAN', birth, lasts))
    if stop is not None:
        fresh = w.math('MULTIPLY', fresh, w.math('LESS_THAN', now, (stop - first) / rate()))
    own = w.math('ADD', w.math('MULTIPLY', w.math('POWER', chance(10), 2.0), 0.85), 0.35)
    if shape in {'BALL', 'STAR'}:  # They come and go softly.
        own = w.math('MULTIPLY', own, w.math('POWER', w.math('MAXIMUM', w.math('SINE', w.math('MULTIPLY', w.math('POWER', w.math('MINIMUM', w.math('MAXIMUM', share, 0.0), 1.0), 0.45), math.pi)), 0.0), 0.6))
    scale = w.out('ShaderNodeCombineXYZ', ((0, own), (1, own), (2, own)))
    placed = w.node('GeometryNodeInstanceOnPoints', (("Points", points), ("Selection", fresh), ("Instance", body)))
    if streak and velocity is not None:
        fast = w.node('ShaderNodeVectorMath', ((0, velocity),), operation='LENGTH').outputs["Value"]
        long_ = w.math('MAXIMUM', w.math('DIVIDE', w.math('MULTIPLY', fast, streak), 2 * size), 1.0)
        scale = w.out('ShaderNodeCombineXYZ', ((0, own), (1, own), (2, w.math('MULTIPLY', own, long_))))
        tree.links.new(w.node('FunctionNodeAlignRotationToVector', (("Vector", velocity),), axis='Z').outputs[0], placed.inputs["Rotation"])
    elif shape == 'SHARD':
        spin = w.out('ShaderNodeCombineXYZ', tuple((i, w.math('MULTIPLY', w.math('ADD', chance(20 + i, -6.3, 6.3), w.math('MULTIPLY', late, chance(24 + i, -14, 14))), 1.0)) for i in range(3)))
        tree.links.new(w.node('FunctionNodeEulerToRotation', ((0, spin),)).outputs[0], placed.inputs["Rotation"])
    tree.links.new(scale, placed.inputs["Scale"])
    out = tree.nodes.new('NodeGroupOutput')
    tree.links.new(placed.outputs[0], out.inputs[0])
    obj.modifiers.new(name, 'NODES').node_group = tree
    return obj


def alive(obj, frame):
    """How many are seen at a frame, and the box around them."""
    scene = bpy.context.scene
    scene.frame_set(int(frame))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    spots = [i.matrix_world.translation[:] for i in depsgraph.object_instances if i.is_instance and i.parent is not None and i.parent.original == obj]
    if not spots:
        return 0, None, None
    spots = np.array(spots)
    return len(spots), spots.min(axis=0), spots.max(axis=0)
