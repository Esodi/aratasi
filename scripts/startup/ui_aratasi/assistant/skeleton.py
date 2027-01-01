# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
A skeleton for the figures of ``add_person``, made from their landmarks, and everything they wear tied to it.

The feet are led by two handles ("step"), and the legs bend to reach them. A foot that stands
therefore stands still, whatever the hips do. All other bones are turned by themselves.

Which bone moves which part of the skin is worked out on a coarse copy of the figure and handed on
to the fine skin: on half a million points the usual way finds no answer, and says it is finished.
"""

import contextlib
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .. import stages
from ..weave import Weave
from . import human
from .base import ToolError, one_line

TAG = "aratasi_skeleton"  # On the skeleton: the name of its figure.
BEAST = "aratasi_beast"  # The same on the skeleton of an animal, which beasts.py makes.
HANGS = "aratasi_hangs"  # On a garment that hangs round both legs, as a skirt does.
LANDMARKS = "aratasi_landmarks"
SIDES = ("L", "R")
FACING = Vector((0.0, -1.0, 0.0))  # Where a figure looks that has not been turned.
_HEAD_HAIR = ("scalp", "eyebrows", "lashes", "stubble", "beard", "moustache")
_FACE = ("eye", "lid top", "lid low", "brow in", "brow out", "cheek", "mouth", "lip top", "lip low",
         "jaw", "tongue", "mouth jaw", "cheek jaw", "lip top jaw", "lip low jaw")  # The bones of face.py and mouth.py.


def on_face(name):
    """Whether a bone moves a part of the face. Nothing but the skin and what grows there hangs on these."""
    return name.partition(".")[0] in _FACE


def people():
    """The people in the scene. A jumper that was made from a copy of somebody's skin still carries the marks of a person, and is none."""
    found = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or "aratasi_kind" not in obj:
            continue
        marks = obj.get(LANDMARKS)
        if marks is not None and "eye" in marks and len(obj.data.vertices):
            points = np.empty(len(obj.data.vertices) * 3, np.float32)
            obj.data.vertices.foreach_get("co", points)
            if points[2::3].max() < marks["eye"][2]:
                continue
        found.append(obj)
    return found


def of(obj):
    """The skeleton that moves ``obj``, or None."""
    if obj is None:
        return None
    if obj.type == 'ARMATURE':
        return obj if TAG in obj else None
    while obj is not None:
        if obj.type == 'ARMATURE' and TAG in obj:
            return obj
        obj = obj.parent
    return None


def mover(obj):
    """The skeleton of a person or an animal that moves ``obj``, or None."""
    while obj is not None:
        if obj.type == 'ARMATURE' and (TAG in obj or BEAST in obj):
            return obj
        obj = obj.parent
    return None


def core(rig):
    """The name of the bone in the middle of the body, that goes where the whole figure goes."""
    return "hips" if "hips" in rig.data.bones else "loin bone"


def looks(rig):
    """Where the head of a person or an animal is at this moment, and which way it looks."""
    bone = rig.pose.bones["head" if "head" in rig.data.bones else "head bone"]
    turned = rig.matrix_world @ bone.matrix @ bone.bone.matrix_local.inverted()
    middle = bone.head if BEAST not in rig else (bone.head + bone.tail) / 2
    return rig.matrix_world @ middle, (turned.to_3x3() @ FACING).normalized()


@contextlib.contextmanager
def lightly(rig):
    """Without what hair and drops do by themselves, so that going through many frames is quick."""
    resting = [m for obj in (rig.children_recursive if rig is not None else ()) if obj.type == 'CURVES' for m in obj.modifiers if m.show_viewport]
    try:
        for modifier in resting:
            modifier.show_viewport = False
        yield
    finally:
        for modifier in resting:
            try:
                modifier.show_viewport = True
            except ReferenceError:
                pass


def body(rig):
    """The skin of the figure that ``rig`` moves."""
    return next((child for child in rig.children if child.type == 'MESH' and (LANDMARKS in child or BEAST in rig and "aratasi_forms" in child)), None)


def _joints(marks, height):
    """Where the bones begin and end: name, from, to, the bone it hangs on, and whether it moves the skin."""
    at = {key: Vector(value) for key, value in marks.items()}
    k = height / 1.8
    bones = []

    def bone(name, a, b, parent="", *, moves=True):
        bones.append((name, Vector(a), Vector(b), parent, moves))

    back = 0.018 * k
    low, waist, ribs = 0.53 * height, 0.595 * height, 0.69 * height
    throat = at["neck front"].z - 0.012 * k
    skull = at["ear"].z - 0.022 * k
    bone("hips", (0, back, low), (0, back, waist))
    bone("spine", (0, back, waist), (0, back, ribs), "hips")
    bone("chest", (0, back, ribs), (0, back, throat), "spine")
    bone("neck", (0, back, throat), (0, 0.006 * k, skull), "chest")
    bone("head", (0, 0.006 * k, skull), (0, 0.006 * k, height), "neck")
    for side, x in (("L", 1.0), ("R", -1.0)):
        def there(point, x=x):
            return Vector((point[0] * x, point[1], point[2]))
        shoulder, elbow, wrist, tip = (at[word] for word in ("shoulder", "elbow", "wrist", "tip of the middle finger"))
        knuckles = wrist.lerp(tip, 0.5)
        bone("shoulder." + side, there((0.025 * k, back, shoulder.z - 0.004 * k)), there(shoulder), "chest")
        bone("upper arm." + side, there(shoulder), there(elbow), "shoulder." + side)
        bone("forearm." + side, there(elbow), there(wrist), "upper arm." + side)
        bone("hand." + side, there(wrist), there(knuckles), "forearm." + side)
        bone("fingers." + side, there(knuckles), there(tip), "hand." + side)
        ankle, toe = at["ankle"], at["tip of the big toe"]
        hip = at.get("hip") or Vector((0.092 * k, 0.014 * k, 0.522 * height))  # Figures of 1.1 and before do not tell it.
        knee = Vector((at["knee"].x, at["knee"].y + 0.052 * k if "hip" in at else -0.006 * k, at["knee"].z))
        ball = Vector((ankle.x, ankle.y + (toe.y - ankle.y) * 0.62, 0.02 * k))
        bone("thigh." + side, there(hip), there(knee), "hips")
        bone("shin." + side, there(knee), there(ankle), "thigh." + side)
        bone("foot." + side, there(ankle), there(ball), "shin." + side)
        bone("toes." + side, there(ball), there((ankle.x, toe.y, 0.014 * k)), "foot." + side)
        bone("step." + side, there(ankle), there(ball), moves=False)
        bone("knee." + side, there(knee + Vector((0, -0.9 * k, 0.25 * k))), there(knee + Vector((0, -0.98 * k, 0.25 * k))), "hips", moves=False)
    return bones


def _set_knees(rig):
    """The handle in front of a knee can be read turned by any angle: find the one that leaves a leg at rest as it is."""
    for side in SIDES:
        bend = rig.pose.bones["shin." + side].constraints[0]
        rest = [(rig.pose.bones[part + side], rig.data.bones[part + side].matrix_local.to_quaternion()) for part in ("thigh.", "shin.")]

        def off(angle, bend=bend, rest=rest):
            bend.pole_angle = math.remainder(angle, math.tau)
            bpy.context.view_layer.update()
            # The same turn can be told as 1 or as 359 degrees.
            turned = [bone.matrix.to_quaternion().rotation_difference(want).angle % math.tau for bone, want in rest]
            return sum(min(turn, math.tau - turn) for turn in turned)
        best = min((math.radians(a) for a in range(-180, 180, 30)), key=off)
        step = math.radians(15)
        while step > 1e-5:
            best = min((best - step, best, best + step), key=off)
            step /= 2
        off(best)


def _made(figure, marks, height):
    called = figure.name + " skeleton"
    data = bpy.data.armatures.new(called)
    rig = bpy.data.objects.new(called, data)
    bpy.context.scene.collection.objects.link(rig)
    rig.matrix_world = figure.matrix_world.copy()
    view = bpy.context.view_layer
    active, chosen = view.objects.active, [obj for obj in view.objects if obj.select_get()]
    with _only(rig):
        bpy.ops.object.mode_set(mode='EDIT')
        for name, a, b, parent, moves in _joints(marks, height):
            new = data.edit_bones.new(name)
            new.head, new.tail, new.use_deform = a, b, moves
            # Every bone has its side to the side, so that all bend about the same direction.
            new.align_roll(Vector((0, -1, 0)) if abs((b - a).normalized().y) < 0.8 else Vector((0, 0, 1)))
            if parent:
                new.parent = data.edit_bones[parent]
        bpy.ops.object.mode_set(mode='OBJECT')
    view.objects.active = active
    for obj in chosen:
        obj.select_set(True)
    data.display_type = 'STICK'
    for side in SIDES:
        bend = rig.pose.bones["shin." + side].constraints.new('IK')
        bend.target, bend.subtarget = rig, "step." + side
        bend.pole_target, bend.pole_subtarget = rig, "knee." + side
        bend.chain_count, bend.use_stretch, bend.iterations = 2, False, 200
        level = rig.pose.bones["foot." + side].constraints.new('COPY_ROTATION')
        level.target, level.subtarget = rig, "step." + side
    for bone in rig.pose.bones:
        bone.rotation_mode = 'QUATERNION'
    _set_knees(rig)
    rig[TAG] = figure.name
    rig["aratasi_height"] = height
    return rig


class _only:
    """``objects`` chosen and the last of them active, for commands that go by that."""

    def __init__(self, *objects):
        self.objects = objects

    def __enter__(self):
        stages.set_mode('OBJECT')
        for obj in bpy.context.view_layer.objects:
            obj.select_set(obj in self.objects)
        bpy.context.view_layer.objects.active = self.objects[-1]

    def __exit__(self, *_error):
        for obj in self.objects:
            try:
                obj.select_set(False)
            except (ReferenceError, RuntimeError):
                pass


def _points(mesh):
    values = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", values)
    return values.reshape(-1, 3).astype(np.float64)


def _weights(obj):
    """How much each group holds each point, as rows of points."""
    table = np.zeros((len(obj.data.vertices), len(obj.vertex_groups)), np.float32)
    for vertex in obj.data.vertices:
        for held in vertex.groups:
            table[vertex.index, held.group] = held.weight
    return table


def _coarse(figure, rig, height):
    """A coarse copy of the skin that knows which bone moves which point. The caller removes it."""
    if figure.get(human.NET) == len(figure.data.vertices):
        return _painted(figure)
    low = figure.copy()
    low.data = figure.data.copy()
    low.modifiers.clear()
    low.vertex_groups.clear()
    low.parent = None
    low.matrix_world = figure.matrix_world.copy()
    bpy.context.scene.collection.objects.link(low)
    with _only(low):
        low.data.remesh_voxel_size = 0.0058 * height
        low.data.use_remesh_fix_poles = False
        bpy.ops.object.voxel_remesh()
    fine = [bone for bone in rig.data.bones if bone.use_deform and on_face(bone.name)]
    for bone in fine:
        bone.use_deform = False
    try:
        with _only(low, rig):
            bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    finally:
        for bone in fine:
            bone.use_deform = True
    for group in [group for group in low.vertex_groups if on_face(group.name)]:
        low.vertex_groups.remove(group)
    low.modifiers.clear()
    table = _weights(low)
    names = [group.name for group in low.vertex_groups]
    points = _points(low.data)
    # The thighs nearly touch, and what is so near is shared: nothing of one side may go along with the other.
    across = np.clip((points[:, 0] / (0.012 * height) + 1) / 2, 0, 1)
    for i, name in enumerate(names):
        if name.startswith(("thigh", "shin", "foot", "toes")):
            table[:, i] *= across if name.endswith(".L") else 1 - across
    total = table.sum(axis=1)
    lost = total < 1e-4
    if lost.mean() > 0.02:
        name, data = low.name, low.data
        bpy.data.objects.remove(low)
        bpy.data.meshes.remove(data)
        raise ToolError("the skin of {:s} could not be tied to a skeleton: {:.0f} % of it found no bone. It is no longer one closed skin ({:s})".format(
            one_line(figure.name), 100 * float(lost.mean()), one_line(name)))
    table[~lost] /= total[~lost, None]
    # A skull does not bend: the whole face goes with the head, and only the skin of the throat and the nape gives way.
    if "head" in names:
        nominal = points * 1.75 / height
        back = np.clip((nominal[:, 1] + 0.05) / 0.12, 0, 1)
        share = np.clip((nominal[:, 2] - 1.448 - 0.047 * back) / (0.082 + 0.018 * back), 0, 1) * np.clip((0.125 - np.abs(nominal[:, 0])) / 0.04, 0, 1)
        share = share * share * (3 - 2 * share)
        table *= 1 - share[:, None]
        table[:, names.index("head")] += share
    for i, group in enumerate(low.vertex_groups):
        rounded = np.round(table[:, i], 3)
        group.remove(range(len(points)))
        for value in np.unique(rounded):
            if value > 0.002:
                group.add(np.nonzero(rounded == value)[0].tolist(), float(value), 'REPLACE')
    return low


def _painted(figure):
    """The same from the net the figure was made with: its points come first in the finer skin, and how bones hold them was painted by hand."""
    net = human.pack()
    data = bpy.data.meshes.new(figure.name + " net")
    data.from_pydata(_points(figure.data)[:net.skin], [], net.faces)
    low = bpy.data.objects.new(figure.name + " net", data)
    low.matrix_world = figure.matrix_world.copy()
    bpy.context.scene.collection.objects.link(low)
    for name, shares in human.weights().items():
        group = low.vertex_groups.new(name=name)
        rounded = np.round(shares, 2)
        for value in np.unique(rounded[rounded > 0.004]):
            group.add(np.flatnonzero(rounded == value).tolist(), float(value), 'REPLACE')
    return low


def _hand_on(low, other, rig):
    """Give ``other`` what the coarse copy knows, and let the skeleton move it."""
    for group in low.vertex_groups:
        if group.name not in other.vertex_groups:
            other.vertex_groups.new(name=group.name)
    pass_on = other.modifiers.new("Weights", 'DATA_TRANSFER')
    pass_on.object, pass_on.use_vert_data = low, True
    pass_on.data_types_verts, pass_on.vert_mapping = {'VGROUP_WEIGHTS'}, 'POLYINTERP_NEAREST'
    with _only(other):
        while other.modifiers[0] != pass_on:
            bpy.ops.object.modifier_move_to_index(modifier=pass_on.name, index=0)
        if other.data.shape_keys is None and other.data.users > 1:
            other.data = other.data.copy()
        bpy.ops.object.modifier_apply(modifier=pass_on.name)
    follow = other.modifiers.new("Skeleton", 'ARMATURE')
    follow.object = rig
    index = list(other.modifiers).index(follow)
    thick = next((i for i, m in enumerate(other.modifiers) if m.type in {'SOLIDIFY', 'BEVEL', 'SUBSURF', 'NODES', 'MULTIRES'}), index)
    if thick < index:
        with _only(other):
            bpy.ops.object.modifier_move_to_index(modifier=follow.name, index=thick)
    held = sum(1 for vertex in other.data.vertices if vertex.groups) if len(other.data.vertices) < 60_000 else None
    return held


def _to_bone(rig, obj, bone):
    place = obj.matrix_world.copy()
    obj.parent, obj.parent_type, obj.parent_bone = rig, 'BONE', bone
    bpy.context.view_layer.update()
    obj.matrix_world = place


def bind(curves, figure, *, points=False):
    """
    Tell every strand (or every point of a line) which point of the skin it belongs to, and how the skin lies there at rest.
    Known once, nothing has to be searched for at each frame, on half a million points.
    """
    data = curves.data
    places = np.empty(len(data.points) * 3, np.float32)
    data.points.foreach_get("position", places)
    places = places.reshape(-1, 3)
    if not points:
        first = np.empty(len(data.curves), np.int32)
        data.curves.foreach_get("first_point_index", first)
        places = places[first]
    mesh = figure.data
    skin = _points(mesh)
    normals = np.empty(len(skin) * 3, np.float32)
    mesh.vertex_normals.foreach_get("vector", normals)
    low, high = places.min(axis=0) - 0.02, places.max(axis=0) + 0.02
    near = np.flatnonzero(((skin > low) & (skin < high)).all(axis=1))
    near = near if len(near) else np.arange(len(skin))
    tree = KDTree(len(near))
    for number, place in zip(near.tolist(), skin[near].tolist()):
        tree.insert(place, number)
    tree.balance()
    index = np.array([tree.find(place)[1] for place in places.tolist()], np.int32)
    domain = 'POINT' if points else 'CURVE'
    for name, kind, key, values in (("skin_point", 'INT', "value", index), ("skin_rest", 'FLOAT_VECTOR', "vector", skin[index].astype(np.float32)),
                                    ("skin_facing", 'FLOAT_VECTOR', "vector", normals.reshape(-1, 3)[index])):
        kept = data.attributes.get(name)
        if kept is not None:
            data.attributes.remove(kept)
        data.attributes.new(name, kind, domain).data.foreach_set(key, values.ravel())


def on_skin(w, skin):
    """
    In a weave: where the skin is now for each strand that was told by :func:`bind`, and which way it looks there. Returns the place
    of the skin, its direction, and the turn it has made since it was at rest. ``skin`` is its geometry.
    """
    def own(word, kind):
        return w.out('GeometryNodeInputNamedAttribute', (("Name", word),), data_type=kind)

    def now(field):
        return w.out('GeometryNodeSampleIndex', (("Geometry", skin), ("Value", w.out(field)), ("Index", own("skin_point", 'INT'))), data_type='FLOAT_VECTOR', domain='POINT')
    facing = now('GeometryNodeInputNormal')
    was = w.vector('NORMALIZE', own("skin_facing", 'FLOAT_VECTOR'))
    axis = w.vector('CROSS_PRODUCT', was, facing)
    straight = w.node('ShaderNodeVectorMath', ((0, was), (1, w.vector('NORMALIZE', facing))), operation='DOT_PRODUCT').outputs["Value"]
    angle = w.math('ARCCOSINE', w.math('MINIMUM', w.math('MAXIMUM', straight, -1.0), 1.0))
    return now('GeometryNodeInputPosition'), facing, w.out('FunctionNodeAxisAngleToRotation', (("Axis", axis), ("Angle", angle))), own("skin_rest", 'FLOAT_VECTOR')


def _hair_nodes():
    """Strands on a body that bends: each goes where its root goes, and turns as the skin there does."""
    name = "Aratasi hair on its skin"
    tree = bpy.data.node_groups.get(name)
    if tree is not None:
        return tree
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    face = tree.interface
    face.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    face.new_socket("Skin", in_out='INPUT', socket_type='NodeSocketObject')
    face.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    w = Weave(tree)
    start, end = tree.nodes.new('NodeGroupInput'), tree.nodes.new('NodeGroupOutput')
    skin = w.node('GeometryNodeObjectInfo', (("Object", start.outputs["Skin"]),), transform_space='RELATIVE').outputs["Geometry"]
    place, _facing, turn, rest = on_skin(w, skin)
    off = w.out('FunctionNodeRotateVector', (("Vector", w.vector('SUBTRACT', w.out('GeometryNodeInputPosition'), rest)), ("Rotation", turn)))
    move = w.node('GeometryNodeSetPosition', (("Geometry", start.outputs["Geometry"]), ("Position", w.vector('ADD', place, off))))
    tree.links.new(move.outputs[0], end.inputs[0])
    return tree


def _hair(rig, figure, hair):
    if any(word in hair.name.lower() for word in _HEAD_HAIR) and ("lid top.L" not in rig.data.bones or "scalp" in hair.name.lower()):
        _to_bone(rig, hair, "head")
        return
    if any(m.type == 'NODES' and m.node_group == _hair_nodes() for m in hair.modifiers):
        return
    hair.parent, hair.parent_type = figure, 'OBJECT'
    hair.matrix_parent_inverse, hair.matrix_basis = Matrix(), Matrix()
    bind(hair, figure)
    tree = _hair_nodes()
    follow = hair.modifiers.new("On moving skin", 'NODES')
    follow.node_group = tree
    socket = next(item for item in tree.interface.items_tree if item.name == "Skin")
    getattr(follow.properties.inputs, socket.identifier).value = figure


def wear(rig, others, low=None):
    """
    Tie what a figure wears or holds to its skeleton. What lies along the skin bends with it; anything else, such as a
    hat or a cup, goes along with the nearest bone. Returns what was done, in words.
    """
    figure = body(rig)
    others = [obj for obj in others if obj != figure and obj != rig and not (obj.parent == rig)]
    if not others:
        return ""
    own = low is None
    said = []
    keep = _at_rest(rig)
    try:
        low = low or _coarse(figure, rig, rig["aratasi_height"])
        tree = BVHTree.FromPolygons([v.co[:] for v in low.data.vertices], [p.vertices[:] for p in low.data.polygons])
        into = rig.matrix_world.inverted()
        for obj in others:
            if obj.type == 'CURVES':
                _hair(rig, figure, obj)
                continue
            place = into @ obj.matrix_world
            if obj.type == 'MESH' and len(obj.data.vertices):
                points = _points(obj.data)
                some = points[np.linspace(0, len(points) - 1, min(len(points), 400)).astype(int)]
                near = [tree.find_nearest(place @ Vector(p))[3] for p in some]
                span = max(obj.dimensions)
                if np.median(near) < 0.022 * rig["aratasi_height"] and span > 0.12 * rig["aratasi_height"]:
                    _worn(rig, low, obj)
                    if obj.get(HANGS):
                        _drape(figure, obj)
                    said.append("{:s} bends with the body".format(one_line(obj.name)))
                    continue
            middle = place @ (sum((Vector(c) for c in obj.bound_box), Vector()) / 8 if obj.type in {'MESH', 'CURVE', 'FONT', 'SURFACE', 'META'} else Vector())
            bone = min((b for b in rig.data.bones if b.use_deform and not on_face(b.name)), key=lambda b: _off(middle, b.head_local, b.tail_local))
            _to_bone(rig, obj, bone.name)
            said.append("{:s} goes along with the {:s}".format(one_line(obj.name), _word(bone.name)))
    finally:
        if own and low is not None:
            data = low.data
            bpy.data.objects.remove(low)
            bpy.data.meshes.remove(data)
        _put_back(rig, keep)
    return "; ".join(said)


def _worn(rig, low, obj):
    place = obj.matrix_world.copy()
    _hand_on(low, obj, rig)
    obj.parent, obj.parent_type = rig, 'OBJECT'
    obj.matrix_parent_inverse = Matrix()
    bpy.context.view_layer.update()
    obj.matrix_world = place


def _drape(figure, obj):
    """
    A skirt is no skin: weighted as the skin nearest to it, it would tear between the legs. Each side goes with its own leg, the
    middle with both, and the nearer the hips, the less with either, so that it swings as one piece of cloth.
    """
    marks = figure[LANDMARKS]
    height, hip = marks["top of the head"][2], marks["hip"][2]
    for name in ("hips", "thigh.L", "thigh.R"):
        if name not in obj.vertex_groups:
            obj.vertex_groups.new(name=name)
    names = {group.index: group.name for group in obj.vertex_groups}
    legs = {index for index, name in names.items() if name.startswith(("thigh", "shin", "foot", "toes"))}

    def smooth(p):
        p = max(0.0, min(1.0, p))
        return p * p * (3 - 2 * p)

    for vertex in obj.data.vertices:
        x, _y, z = vertex.co
        if z > hip + 0.08 * height:
            continue
        held = {g.group: g.weight for g in vertex.groups}
        leg = smooth((hip + 0.035 * height - z) / (0.09 * height))
        left = smooth((x / (0.05 * height) + 1) / 2)
        rest = {index: weight for index, weight in held.items() if index not in legs and weight > 0}
        total = sum(rest.values())
        if total < 1e-4:
            rest, total = {obj.vertex_groups["hips"].index: 1.0}, 1.0
        wanted = {index: weight / total * (1 - leg) for index, weight in rest.items()}
        wanted[obj.vertex_groups["thigh.L"].index] = leg * left
        wanted[obj.vertex_groups["thigh.R"].index] = leg * (1 - left)
        for index in held:
            if index not in wanted:
                obj.vertex_groups[index].remove([vertex.index])
        for index, weight in wanted.items():
            obj.vertex_groups[index].add([vertex.index], weight, 'REPLACE')


def _off(point, a, b):
    along = b - a
    share = max(0.0, min(1.0, (point - a).dot(along) / max(along.length_squared, 1e-12)))
    return (a + along * share - point).length


def _word(bone):
    name, _dot, side = bone.partition(".")
    return ("left " if side == "L" else "right " if side == "R" else "") + name


def _at_rest(rig):
    was = rig.data.pose_position
    rig.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    return was


def _put_back(rig, was):
    rig.data.pose_position = was
    bpy.context.view_layer.update()


def give(figure):
    """The skeleton of a figure of ``add_person``; it is made if it has none. Returns it, and what was tied to it."""
    rig = of(figure)
    if rig is not None:
        return rig, ""
    figure = figure if LANDMARKS in figure else figure.parent if figure.parent and LANDMARKS in figure.parent else None
    if figure is None or figure.type != 'MESH':
        raise ToolError("only figures made with add_person can act by themselves. For anything else use animate, travel, or a skeleton of "
                        "your own: find_commands 'armature'")
    if figure.data.shape_keys is not None or any(m.type == 'ARMATURE' for m in figure.modifiers):
        raise ToolError("{:s} already is moved in another way".format(one_line(figure.name)))
    stages.set_mode('OBJECT')
    from . import likeness
    with likeness.as_made(figure):
        return _given(figure)


def _given(figure):
    marks = {key: list(value) for key, value in figure[LANDMARKS].items()}
    height = marks["top of the head"][2]
    scale = figure.matrix_world.to_scale()
    if max(scale) - min(scale) > 0.01 * max(scale):
        raise ToolError("{:s} is stretched out of its proportions. Put that right first: update_object with name {!r} and scale_by {!s}".format(
            one_line(figure.name), one_line(figure.name), [round(scale.z / v, 6) for v in scale]))
    rig = _made(figure, marks, height)
    low = None
    try:
        low = _coarse(figure, rig, height)
        low.matrix_world = figure.matrix_world.copy()
        with_it = list(figure.children)
        place = figure.matrix_world.copy()
        _hand_on(low, figure, rig)
        figure.parent, figure.parent_type = rig, 'OBJECT'
        figure.matrix_parent_inverse = Matrix()
        figure.matrix_world = place
        for child in with_it:
            if child.type == 'CURVES':
                _hair(rig, figure, child)
            elif "eye" in child.name.lower():
                _to_bone(rig, child, "head")
        rest = [child for child in with_it if child.type != 'CURVES' and "eye" not in child.name.lower()]
        said = wear(rig, rest, low)
    except Exception:
        if figure.parent == rig:
            place = figure.matrix_world.copy()
            figure.parent = None
            figure.matrix_world = place
        for modifier in [m for m in figure.modifiers if m.type == 'ARMATURE' or m.name == "Weights"]:
            figure.modifiers.remove(modifier)
        bpy.data.armatures.remove(rig.data)
        raise
    finally:
        if low is not None:
            try:
                data = low.data
                bpy.data.objects.remove(low)
                bpy.data.meshes.remove(data)
            except ReferenceError:
                pass
    relax(rig)
    bpy.context.view_layer.update()
    return rig, said


# -----------------------------------------------------------------------------
# Turning joints

_BACKWARD = {"shin"}


def axes(rig, name):
    """
    What a joint turns about, in the figure's own directions: forwards (the way it bends by nature), to the side
    (away from the body; the trunk to its left), and around itself (the trunk to its left, a limb inwards).
    """
    bone = rig.data.bones[name]
    along = (bone.tail_local - bone.head_local).normalized()
    part, _dot, side = name.partition(".")
    out = 1.0 if side != "R" else -1.0
    if not side:
        # A trunk stands upright: it bows forward, leans to its left, and turns to its left.
        return Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
    if part in {"foot", "toes", "step"}:
        return Vector((-1, 0, 0)), Vector((0, -out, 0)), Vector((0, 0, -out))
    bend = along.cross(-FACING if part in _BACKWARD else FACING).normalized()
    if part in {"hand", "fingers"}:  # The palm looks to the thigh: hands close towards it.
        bend = along.cross(Vector((-out, 0, 0))).normalized()
        return bend, along.cross(FACING).normalized(), along * -out
    return bend, Vector((0, -out, 0)), along * -out


def turn(rig, name, forward=0.0, side=0.0, twist=0.0):
    """The turn of a joint by so many degrees from how it is at rest, as it is saved."""
    a, b, c = axes(rig, name)
    whole = Quaternion(b, math.radians(side)) @ Quaternion(a, math.radians(forward)) @ Quaternion(c, math.radians(twist))
    rest = rig.data.bones[name].matrix_local.to_quaternion()
    return rest.inverted() @ whole @ rest


RELAXED = {"upper arm": (2, -21, 0), "forearm": (8, 0, 0), "fingers": (14, 0, 0), "hand": (0, 0, 0)}


def relax(rig):
    """Let the arms hang, as someone does who stands and waits."""
    for bone in rig.pose.bones:
        bone.location = (0, 0, 0)
        part = bone.name.partition(".")[0]
        bone.rotation_quaternion = turn(rig, bone.name, *RELAXED[part]) if part in RELAXED else (1, 0, 0, 0)


def basis(rig, name, moved):
    """What is saved for a bone that hangs on nothing, when ``moved`` is how it has been moved from its rest."""
    rest = rig.data.bones[name].matrix_local
    return rest.inverted() @ moved @ rest


def moved(rig, name, values):
    """The other way round: how a bone has been moved, from what is saved."""
    rest = rig.data.bones[name].matrix_local
    return rest @ values @ rest.inverted()
