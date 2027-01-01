# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Four-legged animals of ``form_body`` that walk, trot, run, turn, sit, lie, eat and are alive.

A gait is planned as animals go: every foot has its moment in the stride and stays down for its share of it. How long a stride is and how
quick follows from the length of the legs and the speed, by the rule that holds from cats to horses (Alexander): animals of any size move
alike when speed squared over leg length is the same. First come the footprints, then the trunk as high as the standing legs reach, then
every leg to its print, then what follows by itself: neck, tail and ears.

Legs are worked out as they are built. Behind, thigh and foot stay nearly parallel, so that knee and heel fold together. In front, the
shoulder blade swings along, and the wrist folds only while the foot is in the air.
"""

import json
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

from .. import stages
from . import acting, animals, forms, skeleton
from .base import ToolError, figure as number, find, one_line, out_of_sight, rounded, vector

TAG = skeleton.BEAST  # On the skeleton: the name of its animal.
KIND = "aratasi_beast_kind"
JOINTS_AT, STEPS = "aratasi_joints", "aratasi_steps"
MOTIONS = ('WALK', 'TROT', 'RUN', 'TURN', 'STAND', 'SIT', 'LIE', 'EAT', 'LOOK', 'ALIVE')
GOING = ('WALK', 'TROT', 'RUN')
DOWN = ('SIT', 'LIE', 'EAT')
SIDES = (("L", 1.0), ("R", -1.0))
LEGS = ("hind L", "front L", "hind R", "front R")
NEEDED = ("loin", "hip", "back", "neck", "nape", "poll", "nose", "blade", "shoulder", "elbow", "wrist", "front ball", "front toe", "knee", "heel", "hind ball", "hind toe")
_HEAD = {"head", "cheek", "brow", "muzzle", "lips", "jaw", "nose", "nostrils", "mouth", "ears", "inside of the ears", "bridge of the nose", "pads", "chin", "whiskers",
         "nostril wing", "spot above the eye", "eyelids", "eye opening"}

_TRUNK = ("trunk", "belly", "back", "body", "torso", "barrel", "ribs")

# When each foot lands, as a share of the stride, how long it stays down, and what else belongs to a gait. The angles are radians.
#   speed: speed squared over leg length and gravity; most: beyond that an animal changes its gait.
GAITS = {
    'WALK': {"land": {"hind L": 0.0, "front L": 0.25, "hind R": 0.5, "front R": 0.75}, "down": 0.63, "speed": 0.21, "least": 0.03, "most": 0.62, "lift": 0.11, "fold": 0.65, "ramp": 0.8, "narrow": 0.9},
    'TROT': {"land": {"hind L": 0.0, "front R": 0.0, "hind R": 0.5, "front L": 0.5}, "down": 0.44, "speed": 0.95, "least": 0.4, "most": 3.0, "lift": 0.17, "fold": 1.0, "ramp": 1.4, "narrow": 0.72},
    'RUN': {"land": {"hind R": 0.0, "hind L": 0.11, "front R": 0.40, "front L": 0.52}, "down": 0.26, "speed": 6.5, "least": 1.8, "most": 22.0, "lift": 0.26, "fold": 1.35, "ramp": 2.2, "narrow": 0.6},
}
# How an animal carries itself: how far the back bends when it runs, how it holds neck and tail (in walk, trot and run), how much it sways.
WAYS = {
    "DOG": {"bend": 0.30, "neck": (0.10, 0.16, 0.50), "tail": (0.25, 0.45, 0.62), "nod": 0.045, "sway": 0.05, "wag": 0.30, "ears": 0.5},
    "CAT": {"bend": 0.38, "neck": (0.30, 0.32, 0.55), "tail": (0.10, 0.15, 0.30), "nod": 0.02, "sway": 0.06, "wag": 0.16, "ears": 0.05},
    "HORSE": {"bend": 0.07, "neck": (0.14, 0.05, 0.36), "tail": (0.12, 0.40, 0.75), "nod": 0.07, "sway": 0.035, "wag": 0.10, "ears": 0.10},
}
WAYS["WOLF"] = {**WAYS["DOG"], "neck": (0.24, 0.26, 0.5), "ears": 0.06, "tail": (0.05, 0.2, 0.5), "wag": 0.12}
WAYS["TIGER"] = WAYS["LION"] = {**WAYS["CAT"], "bend": 0.30, "neck": (0.26, 0.28, 0.42), "tail": (0.05, 0.1, 0.35), "sway": 0.055}


# -----------------------------------------------------------------------------
# Turns of all frames at once

def _rot(axis, angle):
    """Turns about x, y or z, one for each value of ``angle``."""
    angle = np.asarray(angle, float)
    c, s, one, zero = np.cos(angle), np.sin(angle), np.ones_like(angle), np.zeros_like(angle)
    rows = {"x": (one, zero, zero, zero, c, -s, zero, s, c), "y": (c, zero, s, zero, one, zero, -s, zero, c), "z": (c, -s, zero, s, c, zero, zero, zero, one)}[axis]
    return np.stack(rows, axis=-1).reshape(*angle.shape, 3, 3)


def _held(yaw, pitch, roll=0.0):
    """A part that looks towards ``yaw``, bowed by ``pitch`` and leaning by ``roll`` to its right."""
    return _rot("z", yaw) @ _rot("x", pitch) @ _rot("y", np.broadcast_to(roll, np.shape(yaw)))


def _on(turns, point):
    return turns @ np.asarray(point, float)


def _quaternions(turns):
    """The same as [w, x, y, z], each worked out from its largest part: the others would be the roots of rounding errors."""
    m = turns
    a, b, c = m[:, 0, 0], m[:, 1, 1], m[:, 2, 2]
    x, y, z = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    xy, xz, yz = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    ways = np.stack([np.stack([1 + a + b + c, x, y, z], axis=1), np.stack([x, 1 + a - b - c, xy, xz], axis=1),
                     np.stack([y, xy, 1 - a + b - c, yz], axis=1), np.stack([z, xz, yz, 1 - a - b + c], axis=1)], axis=1)
    best = np.stack([1 + a + b + c, 1 + a - b - c, 1 - a + b - c, 1 - a - b + c], axis=1).argmax(axis=1)
    q = ways[np.arange(len(m)), best]
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def _rest(bone):
    """How a bone lies at rest, as an exact turn."""
    u, _s, v = np.linalg.svd(np.array(bone.matrix_local.to_3x3(), float))
    return u @ v


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


def _calm(values, wide):
    """The same without anything quicker than about ``wide`` frames; the ends stay where they are."""
    values = np.asarray(values, float)
    reach = max(int(math.ceil(wide * 2.5)), 1)
    if wide < 0.3 or len(values) < 3:
        return values.copy()
    kernel = np.exp(-0.5 * (np.arange(-reach, reach + 1) / wide) ** 2)
    kernel /= kernel.sum()
    padded = np.concatenate([np.full((reach, *values.shape[1:]), values[0]), values, np.full((reach, *values.shape[1:]), values[-1])])
    if values.ndim == 1:
        return np.convolve(padded, kernel, "valid")
    return np.stack([np.convolve(padded[:, i], kernel, "valid") for i in range(values.shape[1])], axis=1)


def _late(values, frames):
    """The same, ``frames`` later."""
    at = np.arange(len(values))
    return np.interp(at - frames, at, values)


# -----------------------------------------------------------------------------
# The skeleton

def of(obj):
    """The skeleton that moves an animal, or None."""
    while obj is not None:
        if obj.type == 'ARMATURE' and TAG in obj:
            return obj
        obj = obj.parent
    return None


def body(rig):
    return next((child for child in rig.children if child.type == 'MESH' and forms.KEPT in child), None)


def is_one(obj):
    """Whether ``act`` is asked about an animal and not about a person."""
    return obj is not None and (of(obj) is not None or forms.KEPT in obj or obj.parent is not None and forms.KEPT in obj.parent)


def _waist(at):
    """The middle of the part of the back that bends."""
    return [(a + b) / 2 for a, b in zip(at["loin"], at["back"])]


def _bones(at):
    """Name, from, to, and the bone it hangs on. All names end with "bone", since the parts of the skin have the plain ones."""
    middle = lambda p: (0.0, p[1], p[2])
    hip = middle(at["hip"])
    rows = [("pelvis", hip, middle(at["tail"][0]) if at["tail"] else (0.0, hip[1] * 1.2, hip[2]), ""), ("waist", at["loin"], _waist(at), "pelvis"), ("loin", _waist(at), at["back"], "waist"), ("chest", at["back"], at["neck"], "loin"),
            ("neck", at["neck"], at["nape"], "chest"), ("nape", at["nape"], at["poll"], "neck"), ("head", at["poll"], at["nose"], "nape")]
    parent = "pelvis"
    for i, (a, b) in enumerate(zip(at["tail"], at["tail"][1:])):
        rows.append(("tail {:d}".format(i + 1), a, b, parent))
        parent = "tail {:d}".format(i + 1)
    for side, x in SIDES:
        there = lambda word, x=x: (at[word][0] * x, at[word][1], at[word][2])
        if "ear" in at:
            rows.append(("ear " + side, there("ear"), there("ear tip"), "head"))
        parent = "chest"
        for name, a, b in (("blade", "blade", "shoulder"), ("arm", "shoulder", "elbow"), ("forearm", "elbow", "wrist"), ("front foot", "wrist", "front ball"), ("front toes", "front ball", "front toe")):
            rows.append(("{:s} {:s}".format(name, side), there(a), there(b), parent))
            parent = "{:s} {:s}".format(name, side)
        parent = "pelvis"
        for name, a, b in (("thigh", "hip", "knee"), ("shin", "knee", "heel"), ("hind foot", "heel", "hind ball"), ("hind toes", "hind ball", "hind toe")):
            rows.append(("{:s} {:s}".format(name, side), there(a), there(b), parent))
            parent = "{:s} {:s}".format(name, side)
    return [(name + " bone", a, b, parent and parent + " bone") for name, a, b, parent in rows]


def _known(obj, given):
    """Where the joints of an animal are, in its own directions: known for the ready-made ones, or told by the model."""
    told = json.loads(obj[forms.KEPT])
    fit, kind = told.get("fit", 1.0), told.get("like")
    at = animals.joints(kind) if kind else {}
    at = {key: [[v * fit for v in p] for p in value] if key == "tail" else [v * fit for v in value] for key, value in at.items()}
    into = obj.matrix_world.inverted()
    tail = []
    for row in given or ():
        word = row["joint"].lower().replace("_", " ")
        place = list(into @ vector(row["at"], "at"))
        if word == "tail":
            tail.append(place)
        else:
            at[word] = [abs(place[0]), place[1], place[2]] if word in animals.PAIRS else [0.0, place[1], place[2]]
    if tail:
        at["tail"] = tail
    at.setdefault("tail", [])
    missing = [word for word in NEEDED if word not in at]
    if missing:
        raise ToolError("{:s} is no ready-made animal, so say where its joints are: joints, each with joint and at [x, y, z], on its left side (x above 0), inside the body, as it stands now. "
                        "Missing: {:s}. TAIL can come several times, from its root to its tip".format(one_line(obj.name), ", ".join(word.upper().replace(" ", "_") for word in missing)))
    if not (at["blade"][1] < at["hip"][1] and at["nose"][1] < at["poll"][1]):
        raise ToolError("an animal faces -Y: its nose and front legs have to be at smaller y than its hind legs")
    for word in animals.PAIRS:
        if word in at and at[word][0] < 1e-4 and word not in {"ear", "ear tip"}:
            raise ToolError("{:s} has to be on its left side, with x above 0".format(word.upper().replace(" ", "_")))
    return at, kind


def give(obj, joints=None):
    """The skeleton of an animal; it is made if it has none."""
    rig = of(obj)
    if rig is not None:
        if joints:
            raise ToolError("{:s} has its skeleton already. joints are only for the first time".format(one_line(rig[TAG])))
        return rig, False
    obj = obj if forms.KEPT in obj else obj.parent
    if any(m.type == 'ARMATURE' for m in obj.modifiers) or obj.data.shape_keys is not None:
        raise ToolError("{:s} already is moved in another way".format(one_line(obj.name)))
    scale = obj.matrix_world.to_scale()
    if max(scale) - min(scale) > 0.01 * max(scale):
        raise ToolError("{:s} is stretched out of its proportions. Put that right first".format(one_line(obj.name)))
    at, kind = _known(obj, joints)
    stages.set_mode('OBJECT')
    data = bpy.data.armatures.new(obj.name + " skeleton")
    rig = bpy.data.objects.new(obj.name + " skeleton", data)
    bpy.context.scene.collection.objects.link(rig)
    rig.matrix_world = obj.matrix_world.copy()
    view = bpy.context.view_layer
    active, chosen = view.objects.active, [thing for thing in view.objects if thing.select_get()]
    try:
        with skeleton._only(rig):
            bpy.ops.object.mode_set(mode='EDIT')
            for name, a, b, parent in _bones(at):
                new = data.edit_bones.new(name)
                new.head, new.tail = a, b
                new.align_roll(Vector((0, -1, 0)) if abs((Vector(b) - Vector(a)).normalized().y) < 0.8 else Vector((0, 0, 1)))
                if parent:
                    new.parent = data.edit_bones[parent]
            bpy.ops.object.mode_set(mode='OBJECT')
        data.display_type = 'STICK'
        for bone in rig.pose.bones:
            bone.rotation_mode = 'QUATERNION'
        rig[TAG], rig[JOINTS_AT] = obj.name, json.dumps(at)
        rig[KIND] = kind or ""
        rig["aratasi_height"] = float(at["hip"][2] - min(at["hind ball"][2], at["front ball"][2]))
        rig["aratasi_ground"] = min(float(p[2]) for p in obj.bound_box)
        tie(rig, obj)
    except Exception:
        place = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = place
        for modifier in [m for m in obj.modifiers if m.type == 'ARMATURE' or m.name == "Weights"]:
            obj.modifiers.remove(modifier)
        bpy.data.armatures.remove(data)
        raise
    finally:
        view.objects.active = active
        for thing in chosen:
            thing.select_set(True)
    return rig, True


def _one_piece(mesh):
    """Only the body itself: a crumb that a whisker or a claw left beside it would keep the bones from finding their skin."""
    points = skeleton._points(mesh)
    corners = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", corners)
    if len(corners) != 4 * len(mesh.polygons):
        return
    quads = corners.reshape(-1, 4)
    label = forms._labels(len(points), quads)
    names, many = np.unique(label, return_counts=True)
    if len(names) == 1:
        return
    kept = label == names[many.argmax()]
    number_ = np.cumsum(kept) - 1
    quads = number_[quads[kept[quads[:, 0]]]]
    mesh.clear_geometry()
    mesh.from_pydata(points[kept], [], quads.tolist())
    mesh.update()


def _share_of(obj, points, belongs):
    """Which of ``points`` lie on a part whose name ``belongs`` says yes to: 1 there, 0 elsewhere."""
    named = {group.index for group in obj.vertex_groups if belongs(group.name.removesuffix(" left").removesuffix(" right").lower())}
    if not named:
        return np.zeros(len(points))
    skin = skeleton._points(obj.data)
    every = max(len(skin) // 40_000, 1)
    tree = KDTree(len(range(0, len(skin), every)))
    for i in range(0, len(skin), every):
        tree.insert(skin[i], i)
    tree.balance()
    held = {i: any(g.group in named for g in obj.data.vertices[i].groups) for i in range(0, len(skin), every)}
    return np.array([float(held[tree.find(p)[1]]) for p in points])


def tie(rig, obj):
    """Let the skeleton move the skin, the eyes and the coat."""
    was = skeleton._at_rest(rig)
    place = obj.matrix_world.copy()
    low = obj.copy()
    low.data = obj.data.copy()
    low.modifiers.clear()
    low.vertex_groups.clear()
    low.parent = None
    low.matrix_world = place
    bpy.context.scene.collection.objects.link(low)
    try:
        with skeleton._only(low):
            low.data.remesh_voxel_size = 0.0065 * max(obj.dimensions) / max(obj.matrix_world.to_scale())
            low.data.use_remesh_fix_poles = False
            bpy.ops.object.voxel_remesh()
        _one_piece(low.data)
        ears = [bone for bone in rig.data.bones if bone.name.startswith("ear ")]
        for bone in ears:
            bone.use_deform = False
        # How heat spreads from bones into skin is worked out in metres, and finds nothing on a small body: at the size of a horse it always does.
        larger = Matrix.Scale(1.5 / (float(rig["aratasi_height"]) * max(place.to_scale())), 4)
        stood = rig.matrix_world.copy()
        rig.matrix_world, low.matrix_world = larger @ stood, larger @ place
        bpy.context.view_layer.update()
        try:
            with skeleton._only(low, rig):
                bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        finally:
            low.parent = None
            rig.matrix_world, low.matrix_world = stood, place
            bpy.context.view_layer.update()
            for bone in ears:
                bone.use_deform = True
        low.modifiers.clear()
        table, names, points = skeleton._weights(low), [group.name for group in low.vertex_groups], skeleton._points(low.data)
        if not len(names) or float((table.sum(axis=1) < 1e-4).mean()) > 0.03:
            raise ToolError("the skin of {:s} could not be tied to a skeleton: it is not one closed skin, or its joints are outside of it".format(one_line(obj.name)))
        size = float(rig["aratasi_height"])
        across = np.clip((points[:, 0] / (0.02 * size) + 1) / 2, 0, 1)
        for i, name in enumerate(names):  # Nothing of one side goes along with the other.
            if name.endswith(" L bone"):
                table[:, i] *= across
            elif name.endswith(" R bone"):
                table[:, i] *= 1 - across
        lost = table.sum(axis=1) < 1e-4
        table[~lost] /= table[~lost].sum(axis=1, keepdims=True)
        share, trunk = _share_of(obj, points, lambda part: part in _HEAD), _share_of(obj, points, lambda part: any(word in part for word in _TRUNK))
        edges = np.empty(len(low.data.edges) * 2, np.int32)
        low.data.edges.foreach_get("vertices", edges)
        edges = edges.reshape(-1, 2)
        many = np.maximum(np.bincount(edges.ravel(), minlength=len(points)), 1)

        def flow(values, times):
            """Let values run into each other along the skin."""
            for _ in range(times):
                values = 0.5 * values + 0.5 * (np.bincount(edges[:, 0], values[edges[:, 1]], len(points)) + np.bincount(edges[:, 1], values[edges[:, 0]], len(points))) / many
            return values
        # Where head and neck meet, the skin gives way over a hand's breadth and not at a line.
        share, trunk = flow(share, 10), flow(trunk, 30)
        # Ribs and belly stay with the back: legs only pull at their skin.
        limbs = [i for i, name in enumerate(names) if name.endswith((" L bone", " R bone"))]
        moved = table.sum(axis=1)
        table[:, limbs] *= (1 - 0.8 * trunk)[:, None]
        table *= (moved / np.maximum(table.sum(axis=1), 1e-6))[:, None]
        for i in range(table.shape[1]):
            if table[:, i].any():
                table[:, i] = flow(table[:, i], 6)
        table *= (1 - share)[:, None]
        table[:, names.index("head bone")] += share
        for bone in ears:  # An ear is its own from its root to its tip.
            a, b = np.array(bone.head_local), np.array(bone.tail_local)
            long = np.linalg.norm(b - a)
            along = ((points - a) @ (b - a)) / long ** 2
            off = np.linalg.norm(points - a - np.clip(along, 0, 1.1)[:, None] * (b - a), axis=1)
            much = _smooth(along / 0.45) * _smooth((0.62 * long - off) / (0.25 * long)) * (np.sign(points[:, 0]) == np.sign(a[0])) * (share > 0.4)
            table *= (1 - much)[:, None]
            table = np.concatenate([table, much[:, None]], axis=1)
            low.vertex_groups.new(name=bone.name)
            names.append(bone.name)
        for i, group in enumerate(low.vertex_groups):
            values = np.round(table[:, i], 3)
            group.remove(range(len(points)))
            for value in np.unique(values[values > 0.002]):
                group.add(np.flatnonzero(values == value).tolist(), float(value), 'REPLACE')
        for modifier in [m for m in obj.modifiers if m.type == 'ARMATURE']:
            obj.modifiers.remove(modifier)
        with_it = list(obj.children)
        skeleton._hand_on(low, obj, rig)
        obj.parent, obj.parent_type = rig, 'OBJECT'
        obj.matrix_parent_inverse = Matrix()
        obj.matrix_world = place
        for child in with_it:
            if child.type == 'CURVES':
                if len(child.modifiers):  # It grew on the skin as it was before.
                    skeleton.bind(child, obj)
                skeleton._hair(rig, obj, child)
            else:
                skeleton._to_bone(rig, child, "head bone")
    finally:
        data = low.data
        bpy.data.objects.remove(low)
        bpy.data.meshes.remove(data)
        skeleton._put_back(rig, was)


# -----------------------------------------------------------------------------
# From how it holds itself to its bones

class Beast:
    """An animal, its measures, and the ground under it. Directions and places are its own, as it stood when it got its skeleton."""

    def __init__(self, rig):
        self.rig = rig
        told = json.loads(rig[JOINTS_AT])
        self.at = {key: [np.array(p, float) for p in value] if key == "tail" else np.array(value, float) for key, value in told.items()}
        self.height = float(rig["aratasi_height"])
        self.k, self.low, self.careful = self.height, float(rig["aratasi_ground"]), ()
        scene = bpy.context.scene
        self.rate = scene.render.fps / scene.render.fps_base
        self.place, self.into = rig.matrix_world.copy(), rig.matrix_world.inverted()
        self.ways = WAYS.get(rig.get(KIND, ""), WAYS["DOG"])
        self.hip, self.at["waist"] = self.at["hip"] * (0, 1, 1), np.array(_waist(self.at))
        self.front, self.back = float(self.at["blade"][1]), float(self.at["hip"][1])
        self.long = self.back - self.front
        self.hips = Vector((0, 0, 0))
        self.heights = {}

    def part(self, word, x=1.0):
        return self.at[word] * (x, 1, 1)

    def ground(self, x, y, z=None):
        """How high the ground is there, in the animal's own directions."""
        z = self.low if z is None else z
        origin = self.place @ Vector((x, y, z + 0.45 * self.height))
        down = (self.place.to_3x3() @ Vector((0, 0, -1))).normalized()
        hit, at, *_rest = bpy.context.scene.ray_cast(bpy.context.evaluated_depsgraph_get(), origin, down, distance=4 * self.height * max(self.place.to_scale()))
        return (self.into @ at).z if hit else self.low

    in_the_way = acting.Figure.in_the_way


def _two(upper, lower, to):
    """
    Two rods, as they hang at rest, turned so that they end at ``to``. Turns to the side first, then forwards or back.
    Returns how far the leg leans out, how far each rod is turned, and where they end.
    """
    frames = len(to)
    upper, lower = np.broadcast_to(upper, (frames, 3)), np.broadcast_to(lower, (frames, 3))
    x0 = upper[:, 0] + lower[:, 0]
    r = np.hypot(to[:, 0], to[:, 2])
    out = np.arctan2(to[:, 0], -to[:, 2]) - np.arcsin(np.clip(x0 / np.maximum(r, 1e-9), -1, 1))
    # After leaning out by that much, what is left is to be done in the plane of the leg.
    flat = np.einsum("fji,fj->fi", _rot("y", -out), to)
    a, b = np.hypot(upper[:, 1], upper[:, 2]), np.hypot(lower[:, 1], lower[:, 2])
    far = np.hypot(flat[:, 1], flat[:, 2])
    most, least = 0.9995 * (a + b), 1.02 * np.abs(a - b)
    reached = np.clip(far, least, most)
    way = np.arctan2(flat[:, 2], flat[:, 1])
    at_rest = upper + lower
    bend = np.sign(upper[:, 1] * at_rest[:, 2] - upper[:, 2] * at_rest[:, 1])  # On which side of the line the joint is.
    bend = np.where(bend == 0, 1.0, bend)
    inner = np.arccos(np.clip((a ** 2 + reached ** 2 - b ** 2) / (2 * a * reached), -1, 1))
    first = way - bend * inner
    joint = np.stack([a * np.cos(first), a * np.sin(first)], axis=1)
    end = np.stack([reached * np.cos(way), reached * np.sin(way)], axis=1)
    second = np.arctan2(end[:, 1] - joint[:, 1], end[:, 0] - joint[:, 0])
    turned = lambda now, rod: np.remainder(now - np.arctan2(rod[:, 2], rod[:, 1]) + np.pi, 2 * np.pi) - np.pi
    ends = np.einsum("fij,fj->fi", _rot("y", -out), np.stack([x0, end[:, 0], end[:, 1]], axis=1))
    return -out, turned(first, upper), turned(second, lower), ends


class Pose:
    """How an animal holds itself at every frame. All that is not said is as at rest."""

    def __init__(self, beast, frames):
        self.beast, self.frames = beast, np.asarray(frames)
        count = len(self.frames)
        zero = lambda: np.zeros(count)
        self.hips = np.tile(beast.hip, (count, 1))
        self.yaw = {part: zero() for part in ("pelvis", "loin", "chest", "neck", "nape", "head")}
        self.pitch = {part: zero() for part in self.yaw}
        self.roll = {part: zero() for part in self.yaw}
        self.tail_yaw = np.zeros((count, max(len(beast.at["tail"]) - 1, 0)))
        self.tail_pitch = self.tail_yaw.copy()
        self.ears = zero()
        self.ball = {leg: np.tile(beast.part(leg.split()[0] + " ball", 1.0 if leg.endswith("L") else -1.0), (count, 1)) for leg in LEGS}
        self.fold = {leg: zero() for leg in LEGS}  # In front the wrist, behind the heel, more than it folds by itself.
        self.toe_yaw, self.toe_pitch = {leg: zero() for leg in LEGS}, {leg: zero() for leg in LEGS}
        self.sole = {leg: None for leg in LEGS}  # Behind: how far the foot is turned against the ground, when it lies down.
        self.swing = {leg: np.zeros(count, bool) for leg in LEGS}

    def trunk(self, parts=("pelvis", "loin", "chest")):
        """The turns of these parts and of the waist, which bends half as much as its neighbours, and where each begins."""
        at, turns = self.beast.at, {part: _held(self.yaw[part], self.pitch[part], self.roll[part]) for part in parts}
        turns["waist"] = _held(*((what["pelvis"] + what["loin"]) / 2 for what in (self.yaw, self.pitch, self.roll)))
        spots = {"pelvis": self.hips}
        for (before, a), (part, b) in (((("pelvis", self.beast.hip), ("waist", at["loin"])), (("waist", at["loin"]), ("loin", at["waist"])), (("loin", at["waist"]), ("chest", at["back"])))):
            spots[part] = spots[before] + _on(turns[before], b - a)
        return turns, spots

    def solve(self):
        """The turn of every bone at every frame, where the hips are, and how far the feet are from where they belong."""
        at = self.beast.at
        turns, spots = self.trunk(tuple(self.yaw))
        chain = (("chest", at["back"]), ("neck", at["neck"]), ("nape", at["nape"]), ("head", at["poll"]))
        for (before, a), (part, b) in zip(chain, chain[1:]):
            spots[part] = spots[before] + _on(turns[before], b - a)
        spots["nose"] = spots["head"] + _on(turns["head"], at["nose"] - at["poll"])
        spots["tail"] = [spots["pelvis"] + _on(turns["pelvis"], at["tail"][0] - self.beast.hip)] if at["tail"] else []
        for i in range(self.tail_yaw.shape[1]):
            turns["tail {:d}".format(i + 1)] = _held(self.tail_yaw[:, i], self.tail_pitch[:, i])
            spots["tail"].append(spots["tail"][-1] + _on(turns["tail {:d}".format(i + 1)], at["tail"][i + 1] - at["tail"][i]))
        off = {}
        for leg in LEGS:
            side = leg[-1]
            x = 1.0 if side == "L" else -1.0
            joint = lambda word, x=x: at[word] * (x, 1, 1)
            if leg.startswith("front"):
                trunk, top = turns["chest"], spots["chest"] + _on(turns["chest"], joint("blade") - at["back"])
                into = np.swapaxes(trunk, 1, 2)
                rest = joint("front ball") - joint("blade")
                to = np.einsum("fij,fj->fi", into, self.ball[leg] - top)
                ahead = np.arctan2(to[:, 1], -to[:, 2]) - math.atan2(rest[1], -rest[2])
                swung = 0.36 * np.clip(ahead, -0.9, 0.9)
                blade = _rot("x", swung)
                to = to - _on(blade, joint("shoulder") - joint("blade"))
                fold = _rot("x", self.fold[leg])
                lower = (joint("wrist") - joint("elbow")) + _on(fold, joint("front ball") - joint("wrist"))
                out, first, second, end = _two(joint("elbow") - joint("shoulder"), lower, to)
                lean = _rot("y", out)
                turns["blade " + side], turns["arm " + side], turns["forearm " + side] = trunk @ blade, trunk @ lean @ _rot("x", first), trunk @ lean @ _rot("x", second)
                turns["front foot " + side] = trunk @ lean @ _rot("x", second + self.fold[leg])
                reached = top + _on(turns["blade " + side], joint("shoulder") - joint("blade")) + np.einsum("fij,fj->fi", trunk, end)
                kind = "front toes "
                spots["shoulder " + side] = top + _on(turns["blade " + side], joint("shoulder") - joint("blade"))
                spots["elbow " + side] = spots["shoulder " + side] + _on(turns["arm " + side], joint("elbow") - joint("shoulder"))
            else:
                trunk, top = turns["pelvis"], spots["pelvis"] + _on(turns["pelvis"], joint("hip") - self.beast.hip)
                into = np.swapaxes(trunk, 1, 2)
                foot = joint("hind ball") - joint("heel")
                if self.sole[leg] is None:
                    to = np.einsum("fij,fj->fi", into, self.ball[leg] - top)
                    upper = (joint("knee") - joint("hip")) + _on(_rot("x", self.fold[leg]), foot)
                    out, first, second, end = _two(upper, joint("heel") - joint("knee"), to)
                    lean = _rot("y", out)
                    turns["hind foot " + side] = trunk @ lean @ _rot("x", first + self.fold[leg])
                    reached = top + np.einsum("fij,fj->fi", trunk, end)
                else:
                    turns["hind foot " + side] = _held(self.toe_yaw[leg], self.sole[leg])
                    heel = self.ball[leg] - _on(turns["hind foot " + side], foot)
                    out, first, second, end = _two(joint("knee") - joint("hip"), joint("heel") - joint("knee"), np.einsum("fij,fj->fi", into, heel - top))
                    lean = _rot("y", out)
                    reached = top + np.einsum("fij,fj->fi", trunk, end) + _on(turns["hind foot " + side], foot)
                turns["thigh " + side], turns["shin " + side] = trunk @ lean @ _rot("x", first), trunk @ lean @ _rot("x", second)
                kind = "hind toes "
                spots["knee " + side] = top + _on(turns["thigh " + side], joint("knee") - joint("hip"))
            turns[kind + side] = _held(self.toe_yaw[leg], self.toe_pitch[leg])
            spots[leg] = reached
            off[leg] = np.where(self.swing[leg], 0.0, np.linalg.norm(reached - self.ball[leg], axis=1))
        for side, _x in SIDES:
            if "ear" in at:
                turns["ear " + side] = turns["head"] @ _rot("x", self.ears)
        return turns, spots, off

    def save(self):
        """Give every bone its movement. Returns where joints are, and how far feet are off."""
        rig = self.beast.rig
        turns, spots, off = self.solve()
        for bone in rig.data.bones:
            word = bone.name.removesuffix(" bone")
            rest = _rest(bone)
            own = turns[word]
            if bone.parent is not None:
                own = np.swapaxes(turns[bone.parent.name.removesuffix(" bone")], 1, 2) @ own
            else:
                acting._save(rig, bone.name, "location", self.frames, (self.hips - self.beast.hip) @ rest)
            acting._save(rig, bone.name, "rotation_quaternion", self.frames, _quaternions(rest.T @ own @ rest))
        return spots, off


# -----------------------------------------------------------------------------
# Where it is, and where it goes

def _acts(rig):
    return json.loads(rig.get("aratasi_acts", "[]"))


def _state(beast, frame):
    """Where the animal stands at ``frame``, where it looks, and how it is there: standing, sitting, lying or eating."""
    before = [row for row in _acts(beast.rig) if row[1] <= frame + 1 and len(row) > 3]
    if not before:
        return 0.0, 0.0, 0.0, 'STAND'
    return tuple(max(before, key=lambda row: row[1])[3])


class _Way:
    """The way of hips and chest, by how far it has gone. Turning on the spot counts too, by how far the feet go."""

    def __init__(self, beast, x, y, heading):
        self.beast, self.u, self.rows, self.heading = beast, [0.0], [], heading
        self.rows.append(self._stand(x, y, heading))
        self.end = (x, y, heading)

    def _stand(self, x, y, heading):
        ahead = np.array((math.sin(heading), -math.cos(heading)))
        hips, chest = np.array((x, y)) - ahead * self.beast.back, np.array((x, y)) - ahead * self.beast.front
        return [*hips, heading, *chest, heading]

    def turn(self, heading):
        x, y, was = self.end
        goal = acting._near(heading, was)
        count = max(int(abs(goal - was) / 0.05), 2)
        far = abs(goal - was) * 1.15 * self.beast.long  # Half round in about two seconds, for a dog.
        for share in np.linspace(0, 1, count + 1)[1:]:
            self.rows.append(self._stand(x, y, was + (goal - was) * share))
            self.u.append(self.u[-1] + far / count)
        self.end = (x, y, goal)

    def go(self, points):
        """Through ``points``, in bends that an animal of this length can take."""
        beast = self.beast
        x, y, heading = self.end
        step = 0.02 * beast.long
        for tight in (1.15, 0.85, 0.6, 0.42, 0.3, 0.2):
            line, now, h, todo = [(x, y, heading)], np.array((x, y)), heading, [np.array(p[:2], float) for p in points]
            least = tight * beast.long
            bend, limit = 0.0, sum(np.linalg.norm(b - a) for a, b in zip([now, *todo], todo)) * 1.6 + 7 * least
            gone = 0.0
            while todo and gone < limit:
                way = todo[0] - now
                far = float(np.linalg.norm(way))
                if far < (step if len(todo) == 1 else 0.35 * least):
                    todo.pop(0)
                    continue
                off = acting._near(math.atan2(way[0], -way[1]), h) - h
                want = float(np.clip(off / max(0.25 * least, step), -1 / least, 1 / least))
                bend += float(np.clip(want - bend, -4 * step / least ** 2, 4 * step / least ** 2))
                if far < 0.5 * least and len(todo) == 1:
                    bend = want
                h += bend * min(step, far)
                now = now + min(step, far) * np.array((math.sin(h), -math.cos(h)))
                gone += step
                line.append((*now, h))
            if not todo:
                break
        line = np.array(line)
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line[:, :2], axis=0), axis=1))])
        h0, h1 = line[0, 2], line[-1, 2]

        def there(s):
            """On the line, or straight on beyond its ends."""
            over = np.maximum(s - far[-1], 0) + np.minimum(s, 0)
            h = np.where(s < 0, h0, np.where(s > far[-1], h1, np.interp(s, far, line[:, 2])))
            return np.interp(s, far, line[:, 0]) + over * np.sin(h), np.interp(s, far, line[:, 1]) - over * np.cos(h), h
        hx, hy, hh = there(far - beast.back)
        cx, cy, ch = there(far - beast.front)
        self.rows += np.stack([hx, hy, hh, cx, cy, ch], axis=1)[1:].tolist()
        self.u += (self.u[-1] + far[1:]).tolist()
        # At the end hips and chest are on one line again: what the bend left over is walked straight.
        self.end = (*line[-1, :2], float(line[-1, 2]))

    def at(self, u):
        rows = np.array(self.rows)
        return np.stack([np.interp(u, self.u, rows[:, i]) for i in range(6)], axis=-1)


def _speed_of(gait, height):
    return math.sqrt(GAITS[gait]["speed"] * 9.81 * height)


def _stride(speed, height):
    """How long a stride is at a speed, from the rule for animals of any size."""
    return 2.3 * (speed ** 2 / (9.81 * height)) ** 0.3 * height


def _go(beast, kind, points, facing, seconds, first):
    """Walk, trot, run or turn. Returns the last frame, words, warnings, and what was measured."""
    x, y, heading, _how = _state(beast, first)
    gait, h, said = GAITS['WALK' if kind == 'TURN' else kind], beast.height, []
    way = _Way(beast, x, y, heading)
    if points:
        beast.hips = Vector((x, y, 0))
        with out_of_sight([beast.rig, *beast.rig.children_recursive]):
            points, avoided, through = acting._around(beast, points)
        if avoided:
            said.append("It goes around {:s}.".format(", ".join(map(one_line, avoided[:5]))))
        for name, at in list(through.items())[:3]:
            said.append("WARNING: it goes through {:s} at {!s}. Give path with points that lead around it.".format(one_line(name), rounded(at)[:2]))
        off = acting._near(math.atan2(points[0][0] - x, -(points[0][1] - y)), heading) - heading
        near = math.hypot(points[0][0] - x, points[0][1] - y) < 2.2 * beast.long
        if abs(off) > math.radians(100) or near and abs(off) > math.radians(40):
            way.turn(heading + off)
        way.go(points)
    turned = facing is not None and abs(acting._near(facing, way.end[2]) - way.end[2]) > math.radians(4)
    if turned:
        way.turn(facing)
    far = way.u[-1]
    if far < 0.02 * h:
        raise ToolError("it already is there; give another place in to, or a direction in at to turn to")
    speed = _speed_of(kind if kind != 'TURN' else 'WALK', h)
    ramp = min(gait["ramp"], 0.45 * far / _stride(speed, h) + 0.35)
    if seconds:
        # Longer on the way than the way takes at its middle speed, since it starts and stops.
        for _ in range(12):
            time = (far + ramp * _stride(speed, h)) / speed
            speed *= time / seconds
        share = speed ** 2 / (9.81 * h)
        if not gait["least"] <= share <= gait["most"]:
            limits = [math.sqrt(gait[key] * 9.81 * h) for key in ("least", "most")]
            speed = min(max(speed, limits[0]), limits[1])
            other = {'WALK': 'TROT', 'TROT': 'RUN'}.get(kind) if share > gait["most"] else {'RUN': 'TROT', 'TROT': 'WALK'}.get(kind)
            said.append("NOTE: in {:g} s it would not {:s} but {:s}, so it takes the time this gait needs.".format(seconds, kind.lower(), other.lower() if other else "hurry more than it can" if share > 1 else "stand"))
    stride = _stride(speed, h)
    period = stride / speed
    count = far / stride + ramp  # Of strides, with a slow beginning and end.
    if count < 1.6:
        count = 1.6
    ramp = min(ramp, 0.5 * count)

    def pace(phase):
        """How quick it is at a moment, from 0 to 1."""
        return _smooth(phase / ramp) * _smooth((count - phase) / ramp)
    fine = np.linspace(0, count, int(count * 64) + 2)
    gone = np.concatenate([[0.0], np.cumsum((pace(fine[1:]) + pace(fine[:-1])) / 2 * np.diff(fine))])
    gone *= far / gone[-1]
    where = lambda phase: way.at(np.interp(phase, fine, gone))
    ends = way.at(np.array([far]))[0]

    # Footprints. A step is worth taking if it brings the foot somewhere else.
    settle = 1.05
    last = first + max(int(math.ceil((count + settle) * period * beast.rate)), 2)
    frames = np.arange(first, last + 1)
    phase = (frames - first) / beast.rate / period
    pose = Pose(beast, frames)
    prints, contacts, over = {}, [], {}
    with out_of_sight([beast.rig, *beast.rig.children_recursive]):
        def print_of(leg, row, narrow):
            at = beast.part(leg.split()[0] + " ball", 1.0 if leg.endswith("L") else -1.0)
            base, hd = (row[3:5], row[5]) if leg.startswith("front") else (row[0:2], row[2])
            ahead, out = np.array((math.sin(hd), -math.cos(hd))), np.array((math.cos(hd), math.sin(hd)))
            middle = beast.front if leg.startswith("front") else beast.back
            spot = base + out * at[0] * narrow + ahead * (middle - at[1])
            return np.array((*spot, beast.ground(*spot, over.get(leg, beast.low)) + at[2] - beast.low)), hd
        for leg in LEGS:
            here, hd = print_of(leg, way.at(np.array([0.0]))[0], 1.0)
            goal, hd_end = print_of(leg, ends, 1.0)
            rows, k = [(-9.0, 0.0, here, hd)], 0  # When it leaves for a print, when it is there, the print, and where it looks.
            while True:
                start = gait["land"][leg] + k
                k += 1
                quick = max(float(pace(min(start, count))), float(pace(min(start + 0.85, count))))  # As it goes while the foot is down.
                down = gait["down"] + (0.66 - gait["down"]) * (1 - quick) if gait["down"] < 0.66 else gait["down"]
                until = start + 1 - down
                middle = until + down / 2
                if np.linalg.norm(rows[-1][2] - goal) < 1e-6 and start > count - ramp or start > count + 1:
                    break
                if middle >= count - 0.08 or start >= count - 0.25:
                    spot, hd = goal, hd_end
                else:
                    spot, hd = print_of(leg, where(middle), 1 - (1 - gait["narrow"]) * quick)
                    if np.linalg.norm(spot - goal) < 0.07 * stride:
                        spot, hd = goal, hd_end
                if np.linalg.norm(spot - rows[-1][2]) < 0.012 * h:
                    continue
                rows.append((start, until, spot, hd))
                over[leg] = float(spot[2] - beast.at[leg.split()[0] + " ball"][2] + beast.low)
            prints[leg] = rows
    late = max(row[1] for rows in prints.values() for row in rows)
    keep = phase <= max(late, count) + 0.12
    keep[:3] = True
    frames, phase = frames[keep], phase[keep]
    pose = Pose(beast, frames)
    quick = pace(np.minimum(phase, count))
    line = where(np.minimum(phase, count))
    for leg in LEGS:
        rows = prints[leg]
        front, ball = leg.startswith("front"), pose.ball[leg]
        for i, (start, until, spot, hd) in enumerate(rows):
            stays = rows[i + 1][0] if i + 1 < len(rows) else 1e9
            held = (phase >= until) & (phase <= stays)
            ball[held], pose.toe_yaw[leg][held] = spot, hd
            if held.sum() > 1 and i:
                contacts.append((leg, int(frames[held][0]), int(frames[held][-1]), spot))
            if not i:
                continue
            _s, _u, was, hd0 = rows[i - 1]
            air = (phase > start) & (phase < until)
            share = (phase[air] - start) / (until - start)
            strong = min(1.0, float(np.linalg.norm(spot[:2] - was[:2])) / (0.45 * stride)) ** 0.6
            up = gait["lift"] * h * strong * (1.0 if front else 0.8)
            along = _smooth(share)
            ball[air] = was + (spot - was) * along[:, None]
            ball[air, 2] = np.maximum(was[2] + (spot[2] - was[2]) * along, min(was[2], spot[2])) + up * np.sin(np.pi * share ** 0.85) ** 1.2 + max(spot[2] - was[2], 0) * 0.6 * np.sin(np.pi * share)
            pose.toe_yaw[leg][air] = hd0 + (hd - hd0) * along
            hang = np.sin(np.pi * np.clip(share / 0.95, 0, 1) ** 0.75) ** 1.5
            if front:
                pose.fold[leg][air] = gait["fold"] * strong * hang
            pose.toe_pitch[leg][air] = strong * ((1.15 if beast.rig.get(KIND) == "HORSE" else 0.85) * hang - 0.16 * np.sin(np.pi * np.clip((share - 0.72) / 0.28, 0, 1)))
            # The tips of the toes stay above the ground too.
            toe = beast.at[("front" if front else "hind") + " toe"] - beast.at[("front" if front else "hind") + " ball"]
            tip = _on(_rot("x", pose.toe_pitch[leg][air]), toe)[:, 2]
            floor = np.interp(along, [0, 1], [was[2], spot[2]])
            ball[air, 2] += np.maximum(0, floor + toe[2] - (ball[air, 2] + tip))
            pose.swing[leg][air] = True
    _carried(beast, pose, line, phase, quick, gait, kind, period, prints)
    spots, off = pose.save()
    worst = {leg: float(values.max()) for leg, values in off.items()}
    x, y, heading = way.end
    words = {"WALK": "walks", "TROT": "trots", "RUN": "runs", "TURN": "turns"}[kind]
    if kind != 'TURN':
        words += " {:s} m at up to {:s} m/s, in strides of {:s} m, {:.2g} s each".format(number(far), number(speed), number(stride), period)
    return int(frames[-1]), words, said, contacts, worst, (x, y, heading, 'STAND')


def _carried(beast, pose, line, phase, quick, gait, kind, period, prints):
    """The trunk over the feet, and what follows it: neck, head, tail and ears."""
    h, ways = beast.height, beast.ways
    which = {'WALK': 0, 'TURN': 0, 'TROT': 1, 'RUN': 2}[kind]
    turn = 2 * np.pi
    middle = {leg: gait["land"][leg] + 1 - gait["down"] / 2 for leg in LEGS}  # When half of its time on the ground has gone.
    wave = lambda times, moment: np.cos(turn * times * (phase - moment))
    yaw_h, yaw_c = line[:, 2], line[:, 5]
    calm = 0.07 * period * beast.rate
    if kind in {'WALK', 'TURN'}:  # Over a leg that stands it is highest.
        up_h, up_c = 0.011 * h * wave(2, middle["hind L"]), 0.011 * h * wave(2, middle["front L"])
        bend = np.zeros_like(phase)
    elif kind == 'TROT':  # On its feet it is lowest, and bounces.
        up_h = up_c = -0.032 * h * wave(2, middle["hind L"])
        bend = np.zeros_like(phase)
    else:
        behind, before = (middle["hind L"] + middle["hind R"]) / 2, (middle["front L"] + middle["front R"]) / 2
        up_h, up_c = -0.05 * h * wave(1, behind), -0.05 * h * wave(1, before)
        bend = ways["bend"] * np.cos(turn * (phase - (behind - gait["down"] * 0.5 - 0.05)))  # Gathered when the hind feet land.
    up_h, up_c, bend = up_h * quick, up_c * quick, bend * quick
    sway = ways["sway"] * quick * (1.0 if which == 0 else 0.45 if which == 1 else 0.0)
    lands = gait["land"]["hind L"] + 1 - gait["down"]
    roll_h, roll_c = -0.8 * sway * wave(1, middle["hind L"]), -0.6 * sway * wave(1, middle["front L"])
    twist_h, twist_c = -sway * wave(1, lands), -0.7 * sway * wave(1, gait["land"]["front L"] + 1 - gait["down"])

    # The ground under each pair of feet, and how high the legs that stand let the trunk be.
    def under(pair):
        found = []
        for side in "LR":
            rows = prints["{:s} {:s}".format(pair, side)]
            found.append(np.interp(phase, [row[1] for row in rows], [row[2][2] for row in rows]))
        return (found[0] + found[1]) / 2 - beast.at[pair + " ball"][2]
    floor_h, floor_c = under("hind"), under("front")
    at = beast.at
    want_h, want_c = floor_h + at["hip"][2] + up_h, floor_c + at["blade"][2] + up_c
    pose.yaw["pelvis"], pose.yaw["chest"], pose.yaw["loin"] = yaw_h + twist_h, yaw_c + twist_c, (yaw_h + yaw_c) / 2
    pose.roll["pelvis"], pose.roll["chest"], pose.roll["loin"] = roll_h, roll_c, (roll_h + roll_c) / 2
    flat = lambda v: math.hypot(v[1], v[2])
    blade = at["blade"] - at["shoulder"]
    rods = {"hind": 0.992 * (flat(at["knee"] - at["hip"] + at["hind ball"] - at["heel"]) + flat(at["heel"] - at["knee"])),
            "front": 0.985 * (flat(at["elbow"] - at["shoulder"]) + flat(at["front ball"] - at["elbow"]))}
    level = (at["blade"] - at["back"]) * (0, 1, 1)
    pose.hips = np.stack([line[:, 0], line[:, 1], want_h], axis=1)

    def too_high(pair, middle, turned):
        """By how much the trunk is higher there than the legs that stand can reach."""
        found = np.zeros(len(phase))
        for side, x in SIDES:
            leg = "{:s} {:s}".format(pair, side)
            top = middle + _on(turned, (at["hip"] if pair == "hind" else at["blade"] - at["back"]) * (x, 1 if pair == "front" else 0, 1 if pair == "front" else 0))
            spare = 0.0 if pair == "hind" else 0.2 * abs(blade[2])  # The shoulder blade swings along.
            away = np.maximum(np.linalg.norm(pose.ball[leg][:, :2] - top[:, :2], axis=1) - spare, 0)
            most = pose.ball[leg][:, 2] + np.sqrt(np.maximum(rods[pair] ** 2 - away ** 2, (0.35 * rods[pair]) ** 2)) + (blade[2] if pair == "front" else 0)
            found = np.where(pose.swing[leg], found, np.maximum(found, top[:, 2] - most))
        return found
    wide = max(int(calm), 1)
    pitch = np.zeros(len(phase))
    for turn_ in range(5):
        pitch = np.arctan2(want_h - at["hip"][2] - (want_c - at["blade"][2]), beast.long) if not turn_ else pitch
        pose.hips[:, 2] = want_h
        for _ in range(3):  # The chest is as high as the front feet need it, whatever the back does.
            pose.pitch["pelvis"], pose.pitch["loin"], pose.pitch["chest"] = pitch - bend, pitch - 0.1 * bend, pitch + 0.62 * bend
            turns, spots = pose.trunk()
            top = spots["chest"] + _on(turns["chest"], level)
            pitch = pitch + 0.8 * (top[:, 2] - want_c) / beast.long
        # A bent back is shorter: hips and chest share what is missing.
        pose.hips[:, :2] += (0.5 if not turn_ else 0.15) * _calm(line[:, 3:5] - top[:, :2], 0.5 * calm)
        turns, spots = pose.trunk()
        for want, over in ((want_h, too_high("hind", pose.hips, turns["pelvis"])), (want_c, too_high("front", spots["chest"], turns["chest"]))):
            if over.max() > 1e-5:
                grown = np.array([over[max(i - wide, 0):i + wide + 1].max() for i in range(len(over))])
                want -= _calm(grown, calm) + 0.5 * np.maximum(0, over - _calm(grown, calm))
    pose.hips[:, 2] = want_h

    _head(beast, pose, phase, quick, which, line)
    _tail(beast, pose, phase, quick, which, period)
    rise = np.gradient(np.gradient(_calm(pose.hips[:, 2] + up_c, 1.0))) * beast.rate ** 2 / 9.81
    pose.ears = np.clip(ways["ears"] * _late(_calm(rise, 1.5), 0.06 * beast.rate), -0.45, 0.45)


def _head(beast, pose, phase, quick, which, line):
    """It looks where it goes and keeps its head level; the neck takes up what the chest does."""
    ways = beast.ways
    ahead = max(int(0.35 * beast.rate), 1)
    heading = np.concatenate([line[ahead:, 5], np.full(min(ahead, len(line)), line[-1, 5])])[:len(line)]
    heading = _calm(heading + np.clip(heading - line[:, 5], -0.5, 0.5) * 0.4, 0.12 * beast.rate)
    drop = ways["neck"][which] * quick
    if which == 2:
        nod = 1.8 * ways["nod"] * np.cos(2 * np.pi * (phase - 0.72))
    else:
        nod = ways["nod"] * np.cos(4 * np.pi * (phase - 0.40 if which == 0 else phase))
    nod = nod * quick
    chest = pose.pitch["chest"]
    for part, share in (("neck", 0.4), ("nape", 0.75), ("head", 1.0)):
        pose.yaw[part] = pose.yaw["chest"] + (heading - pose.yaw["chest"]) * share
        pose.roll[part] = pose.roll["chest"] * (1 - share)
    pose.pitch["neck"] = 0.45 * chest + drop + nod
    pose.pitch["nape"] = 0.2 * chest + 0.8 * drop + 0.7 * nod
    pose.pitch["head"] = 0.06 * chest + 0.12 * drop + 0.25 * nod


def _tail(beast, pose, phase, quick, which, period):
    ways, count = beast.ways, pose.tail_yaw.shape[1]
    for i in range(count):
        late = (i + 1) * 0.07 * beast.rate
        swing = ways["wag"] * quick * np.sin(2 * np.pi * phase - 0.75 * i) * (0.5 + 0.5 * (i + 1) / count)
        pose.tail_yaw[:, i] = _late(pose.yaw["pelvis"], late) + swing
        lift = ways["tail"][which] * quick * (1.0 + 0.25 * i / max(count, 1))
        wave = (0.10 if which == 2 else 0.04) * quick * np.sin(2 * np.pi * (1 if which == 2 else 2) * phase - 0.8 * i)
        pose.tail_pitch[:, i] = 0.6 * _late(pose.pitch["pelvis"], late) + lift + wave


# -----------------------------------------------------------------------------
# Sitting, lying, eating, and up again

def _in_order(share, begin, end):
    return _smooth((share - begin) / (end - begin))


def _lowered(beast, kind):
    """How an animal holds itself when it sits or lies: places against how it stands, and angles."""
    at, h = beast.at, beast.height
    foot = at["hind ball"] - at["heel"]
    want = {"hips": np.zeros(3), "pelvis": 0.0, "loin": 0.0, "chest": 0.0, "neck": 0.0, "nape": 0.0, "head": 0.0, "sole": 0.0, "front": np.zeros(3), "hind": np.zeros(3)}
    if kind == 'EAT':
        return want
    want["sole"] = 0.07 - math.atan2(-foot[2], -foot[1])  # What lays the foot down flat, from the heel to the toes.
    hip, blade, shoulder, elbow = at["hip"], at["blade"], at["shoulder"], at["elbow"]
    hip_high = beast.low + (0.25 if kind == 'SIT' else 0.27) * (hip[2] - beast.low)
    chest_drop = 0.03 * h if kind == 'SIT' else 0.85 * (elbow[2] - beast.low)
    pitch = math.asin(max(min((hip_high - hip[2] + chest_drop) / beast.long, 0.92), -0.92))
    # The feet in front stay and the hips come up to them, as the back stands up; or the whole animal goes down on the spot.
    ahead = 0.86 * (1 - math.cos(pitch)) * beast.long if kind == 'SIT' else 0.12 * h
    behind = hip[1] - ahead - 1.02 * math.hypot(*foot[1:]) - at["hind ball"][1]
    want.update(hips=np.array((0, -ahead, hip_high - hip[2])), pelvis=pitch * (1.12 if kind == 'SIT' else 1) - (0 if kind == 'SIT' else 0.12), loin=pitch, chest=pitch * (0.94 if kind == 'SIT' else 1),
                neck=-0.10 + 0.12 * pitch if kind == 'SIT' else -0.10, hind=np.array((0.55 * hip[0], behind, 0)))
    if kind == 'SIT':
        want["front"] = np.array((0, 0.05 * h, 0))
    else:  # The elbow lies beside the chest, and the forearm flat in front of it.
        reached = shoulder - blade
        shoulder = blade + _rot("x", np.array([-0.324]))[0] @ reached  # The shoulder blade swings forward with the leg.
        elbow = elbow - at["shoulder"] + shoulder
        top = shoulder[2] - chest_drop
        arm, rod = math.hypot(*(elbow - shoulder)[1:]), math.hypot(*(at["front ball"] - elbow)[1:])
        low = beast.low + 0.11 * h
        back = math.sqrt(max(arm ** 2 - (top - low) ** 2, (0.35 * arm) ** 2))
        reach = math.sqrt(max(rod ** 2 - (low - at["front ball"][2]) ** 2, (0.5 * rod) ** 2))
        want["front"] = np.array((0.15 * shoulder[0], shoulder[1] - ahead + back - reach - at["front ball"][1], 0))
    return want


def _held_down(beast, pose, want, share, base, heading, was=None):
    """Fill ``pose`` with a share of a way of sitting or lying, from 0, standing or as it ``was``, to 1."""
    was = was or _lowered(beast, 'EAT')
    turn = _rot("z", np.full(len(share), heading))
    behind, before = _in_order(share, 0.0, 0.92), _in_order(share, 0.12, 1.0)
    pose.hips = np.array((*base[:2], base[2])) + np.einsum("fij,fj->fi", turn, beast.hip + was["hips"] + (want["hips"] - was["hips"]) * behind[:, None])
    for part in ("pelvis", "loin", "chest", "neck", "nape", "head"):
        pose.yaw[part][:] = heading
        pose.pitch[part] += was[part] + (want[part] - was[part]) * (behind if part in {"pelvis", "loin"} else before)
    for i, leg in enumerate(LEGS):
        front, x = leg.startswith("front"), 1.0 if leg.endswith("L") else -1.0
        begin, by = (how["front" if front else "hind"] * (x, 1, 1) for how in (was, want))
        by = by - begin
        start = {"hind L": 0.16, "hind R": 0.40, "front L": 0.34, "front R": 0.52}[leg]
        gone = _in_order(share, start, start + 0.42)
        up = 0.05 * beast.height * min(1.0, np.linalg.norm(by) / (0.1 * beast.height)) * np.sin(np.pi * gone)
        ball = beast.part(("front" if front else "hind") + " ball", x)
        there = ball + begin + by * gone[:, None] + np.stack([0 * up, 0 * up, up], axis=1)
        pose.ball[leg] = np.array(base) + np.einsum("fij,fj->fi", turn, there)
        pose.toe_yaw[leg][:] = heading
        pose.swing[leg] = (gone > 0.001) & (gone < 0.999)
        if not front and (want["sole"] or was["sole"]):
            pose.sole[leg] = was["sole"] + (want["sole"] - was["sole"]) * _in_order(share, 0.05, 0.85)
    for i in range(pose.tail_yaw.shape[1]):
        pose.tail_yaw[:, i] = heading
    return behind


def _tail_down(beast, pose, share):
    """The tail lies on the ground where the ground is, instead of going through it."""
    count = pose.tail_yaw.shape[1]
    if not count:
        return
    at = beast.at["tail"]
    high = pose.hips + _on(_held(pose.yaw["pelvis"], pose.pitch["pelvis"]), at[0] - beast.hip)
    z = high[:, 2]
    for i in range(count):
        rod = at[i + 1] - at[i]
        long, rest = float(np.linalg.norm(rod)), math.atan2(rod[2], rod[1])
        floor = beast.low + 0.025 * beast.height
        hangs = rest + pose.tail_pitch[:, i]
        least = np.arcsin(np.clip((floor - z) / long, -1, 1))
        pose.tail_pitch[:, i] = np.maximum(hangs, least) - rest
        z = z + long * np.sin(np.maximum(hangs, least))


def _to_ground(beast, pose, share, heading, base):
    """Head down to the ground: as far as the neck reaches, and the rest from the front legs."""
    at = beast.at
    goal = beast.low + base[2] + 0.02 * beast.height

    def nose(much, down):
        turns = {"chest": down, "neck": 0.5 * down + 1.7 * much, "nape": 0.5 * down + 1.6 * much, "head": 0.95 * much + 0.2 * down}
        lower = _rot("x", np.array([down]))[0]
        spot = beast.hip + lower @ (at["back"] - beast.hip)
        for part, a, b in (("chest", "back", "neck"), ("neck", "neck", "nape"), ("nape", "nape", "poll"), ("head", "poll", "nose")):
            spot = spot + _rot("x", np.array([turns[part]]))[0] @ (at[b] - at[a])
        return spot[2] + base[2], turns
    much, down = 0.0, 0.0
    for step in range(200):
        z, turns = nose(much, down)
        if z <= goal:
            break
        if much < 1.0:
            much += 0.01
        elif down < 0.42:
            down += 0.006
        else:
            break
    for part in ("neck", "nape", "head"):
        pose.pitch[part] += turns[part] * share
    for part in ("pelvis", "loin", "chest"):
        pose.pitch[part] += down * share * (0.5 if part == "pelvis" else 1.0)
    return z - goal


def _down(beast, kind, args, first):
    """Sit or lie down, eat from the ground, or stand up from there."""
    x, y, heading, how = _state(beast, first)
    said = []
    horse = beast.rig.get(KIND) == "HORSE"
    if horse and kind in {'SIT', 'LIE'}:
        raise ToolError("a horse stands even when it rests: it hardly ever {:s}. Let it EAT, LOOK or be ALIVE".format("sits" if kind == 'SIT' else "lies down"))
    with out_of_sight([beast.rig, *beast.rig.children_recursive]):
        level = beast.ground(x, y) - beast.low
    base = (x, y, level)
    size = math.sqrt(beast.height / 0.45)
    rows, frame = [], first

    def move(what, up):
        nonlocal frame
        time = (args.get("seconds") if kind in {'SIT', 'LIE', 'STAND'} and args.get("seconds") else {"SIT": 1.1, "LIE": 1.5, "EAT": 0.9}[what] * size)
        rows.append((what, up, frame, frame + max(int(round(time * beast.rate)), 4)))
        frame = rows[-1][3]
    over = {how, kind} == {'SIT', 'LIE'}  # From the one to the other without getting up.
    if how in {'SIT', 'LIE', 'EAT'} and how != kind and not over:
        move(how, True)
        said.append("it stands up first, to frame {:d}".format(frame)) if kind != 'STAND' else None
    elif how == kind:
        raise ToolError("it already {:s}".format({"SIT": "sits", "LIE": "lies", "EAT": "has its head down", "STAND": "stands"}[kind]))
    elif kind == 'STAND':
        raise ToolError("it already stands")
    if kind != 'STAND':
        move(kind, False)
    worst, stays = {leg: 0.0 for leg in LEGS}, []
    for what, up, a, b in rows:
        frames = np.arange(a, b + 1)
        share = np.linspace(1, 0, len(frames)) if up else np.linspace(0, 1, len(frames))
        pose = Pose(beast, frames)
        if what == 'EAT':
            _held_down(beast, pose, _lowered(beast, 'EAT'), share, base, heading)
            off = _to_ground(beast, pose, _smooth(share), heading, base)
            if off > 0.03 * beast.height:
                said.append("NOTE: its mouth stays {:s} m above the ground: its neck is not long enough".format(number(off)))
        else:
            _held_down(beast, pose, _lowered(beast, what), share, base, heading, _lowered(beast, how) if over else None)
            _tail_down(beast, pose, share)
        _spots, off = pose.save()
        worst = {leg: max(worst[leg], float(values.max())) for leg, values in off.items()}
        if what == 'EAT' and not up:  # It bites, chews and moves on a little.
            many = int((args.get("seconds") or 5) * beast.rate)
            stay = np.arange(b, b + many + 1)
            t = (stay - b) / beast.rate
            still = np.clip(np.minimum(t, t[-1] - t) / 0.5, 0, 1)
            pose = Pose(beast, stay)
            _held_down(beast, pose, _lowered(beast, 'EAT'), np.ones(len(stay)), base, heading)
            _to_ground(beast, pose, np.ones(len(stay)), heading, base)
            slow = 0.55 / size
            pose.pitch["head"] += still * 0.10 * np.sin(2 * np.pi * 1.7 / size * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.23 * t))
            pose.pitch["neck"] -= still * 0.05 * np.maximum(0, np.sin(2 * np.pi * slow * t))
            pose.yaw["neck"] += still * 0.14 * np.sin(2 * np.pi * 0.17 * t)
            pose.yaw["nape"] += still * 0.20 * np.sin(2 * np.pi * 0.17 * t)
            pose.yaw["head"] += still * 0.24 * np.sin(2 * np.pi * 0.17 * t)
            pose.save()
            frame = int(stay[-1])
    words = {"SIT": "sits down", "LIE": "lies down", "EAT": "lowers its head to the ground and eats", "STAND": "stands up"}[kind]
    return frame, words, said, [], worst, (x, y, heading, kind)


# -----------------------------------------------------------------------------
# Over whatever else it does

def _more(rig, frames, extra):
    """Add turns to what bones already do. ``extra`` has for each bone turns in the directions of the animal, before what it does."""
    for name, turns in extra.items():
        bone = rig.data.bones.get(name + " bone")
        if bone is None:
            continue
        rest = _rest(bone)
        w, x, y, z = acting._sample(rig, bone.name, "rotation_quaternion", frames).T
        now = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                        2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], axis=1).reshape(-1, 3, 3)
        acting._save(rig, bone.name, "rotation_quaternion", frames, _quaternions(rest.T @ turns @ rest @ now))


def _comes(frames, rate, time=0.45):
    t = (frames - frames[0]) / rate
    time = min(time, t[-1] / 3)
    return _smooth(t / time) * _smooth((t[-1] - t) / time)


def _look(beast, args, first):
    """Head and neck towards a place, for as long as was asked for."""
    if "at" not in args and "to" not in args:
        raise ToolError("give at, the place [x, y, z] it looks at")
    goal = np.array(beast.into @ vector(args.get("at") or args["to"], "at"))
    frames = np.arange(first, first + max(int((args.get("seconds") or 3) * beast.rate), 6) + 1)
    scene, rig, keep = bpy.context.scene, beast.rig, bpy.context.scene.frame_current
    much = _comes(frames, beast.rate)
    yaw, pitch = np.zeros(len(frames)), np.zeros(len(frames))
    some = np.unique(np.linspace(0, len(frames) - 1, min(len(frames), 12)).astype(int))
    rows = []
    with skeleton.lightly(rig):
        for i in some:
            scene.frame_set(int(frames[i]))
            head, chest = rig.pose.bones["head bone"], rig.pose.bones["chest bone"]
            turned = head.matrix.to_3x3() @ head.bone.matrix_local.to_3x3().inverted()
            trunk = chest.matrix.to_3x3() @ chest.bone.matrix_local.to_3x3().inverted()
            way = Vector(goal) - head.head
            looks, ahead = turned @ Vector((0, -1, 0)), trunk @ Vector((0, -1, 0))
            whole = math.remainder(math.atan2(way.x, -way.y) - math.atan2(ahead.x, -ahead.y), math.tau)
            now = math.remainder(math.atan2(looks.x, -looks.y) - math.atan2(ahead.x, -ahead.y), math.tau)
            up = lambda v: math.atan2(v.z, math.hypot(v.x, v.y))
            rows.append((max(min(whole, 1.75), -1.75) - now, max(min(up(looks) - up(way), 0.9), -0.8), abs(whole) - 1.75))
        scene.frame_set(keep)
    rows = np.array(rows)
    yaw, pitch = np.interp(frames, frames[some], rows[:, 0]) * much, np.interp(frames, frames[some], rows[:, 1]) * much
    # Each bone turns by its share, about directions that the bones before it have turned already.
    _more(rig, frames, {"neck": _held(0.30 * yaw, 0.18 * pitch), "nape": _held(0.32 * yaw, 0.27 * pitch), "head": _held(0.38 * yaw, 0.55 * pitch)})
    said = ["NOTE: that place is behind it, further than its neck turns. Let it TURN first."] if rows[:, 2].max() > 0.1 else []
    return int(frames[-1]), "looks at {!s}".format(rounded(args.get("at") or args["to"])), said


def _alive(beast, args, first):
    """What an animal does while it does nothing: it breathes, its ears turn, its tail moves, and now and then it looks about."""
    rig, scene = beast.rig, bpy.context.scene
    last = first + int(args["seconds"] * beast.rate) if args.get("seconds") else max(scene.frame_end, (acting.last_frame(rig) or 1), first + int(5 * beast.rate))
    frames = np.arange(first, last + 1)
    t, much = (frames - first) / beast.rate, _comes(frames, beast.rate, 0.6)
    seed = np.random.default_rng(sum(map(ord, rig.name)))
    mass = 30 * (beast.height / 0.45) ** 3
    breath = 0.89 * mass ** -0.26  # Breaths a second of an animal of that weight at rest, by the rule for mammals.
    slow = lambda speed: sum(np.sin(2 * np.pi * speed * f * t + seed.uniform(0, 7)) / f for f in (1.0, 1.7, 2.9)) / 1.94
    kind = rig.get(KIND, "")
    busy = np.zeros(len(frames))
    for row in _acts(rig):
        if row[2] in GOING or row[2] == 'TURN':
            busy = np.maximum(busy, _smooth((frames - row[0] + 6) / 6) * _smooth((row[1] - frames + 6) / 6))
    still = much * (1 - busy)

    def jerks(every, long):
        """Short movements now and then, quick to come and slower to go."""
        found, at = np.zeros(len(frames)), seed.uniform(0.3, every)
        while at < t[-1] - long:
            here = (t - at) / long
            found += seed.choice((-1, 1)) * seed.uniform(0.5, 1) * _smooth(here / 0.25) * _smooth((1 - here) / 0.6) * (here > 0) * (here < 1)
            at += long + seed.uniform(0.4, 1.6) * every
        return found
    look_yaw, look_pitch = 0.34 * jerks(3.4, 2.2) + 0.03 * slow(0.21), 0.10 * jerks(4.5, 1.8) + 0.015 * slow(0.3)
    extra = {"neck": _held(0.3 * look_yaw * still, 0.2 * look_pitch * still + 0.008 * still * np.sin(2 * np.pi * breath * t)),
             "nape": _held(0.3 * look_yaw * still, 0.3 * look_pitch * still), "head": _held(0.4 * look_yaw * still, 0.5 * look_pitch * still)}
    for side in "LR":
        flick = 0.45 * jerks(1.8, 0.35 if kind != "DOG" else 0.5) * (0.35 if kind == "DOG" else 1.0)
        extra["ear " + side] = _rot("z", flick * much) @ _rot("x", 0.3 * flick * much)
    count = len(beast.at["tail"]) - 1
    glad = kind == "DOG" and args.get("times", 1) and _state(beast, first)[3] != 'LIE'
    for i in range(count):
        if glad:  # Wagging comes and goes.
            wag = (0.16 + 0.10 * i) * (0.55 + 0.45 * slow(0.18)) * np.sin(2 * np.pi * 2.6 * t - 0.55 * i)
        elif kind == "HORSE":
            wag = 0.5 * jerks(3.5, 0.9) * (0.5 + 0.3 * i)
        else:
            wag = (0.10 + 0.09 * i) * np.sin(2 * np.pi * 0.42 * t - 0.8 * i) * (0.6 + 0.4 * slow(0.15))
        extra["tail {:d}".format(i + 1)] = _rot("z", wag * still)
    _more(rig, frames, extra)
    # Ribs that rise and fall. The front legs and the neck hang on the chest and must not grow with it.
    chest = rig.pose.bones["chest bone"]
    wide = 1 + 0.018 * much * (1 - np.cos(2 * np.pi * breath * (1 + 1.2 * busy) * t)) / 2
    for child in chest.bone.children:
        child.inherit_scale = 'NONE'
    acting._save(rig, chest.name, "scale", frames, np.stack([wide, np.ones(len(t)), wide], axis=1))
    return int(last), "is alive: it breathes {:.0f} times a minute, moves ears{:s} and looks about".format(breath * 60, " and tail" if count else ""), []


# -----------------------------------------------------------------------------
# What came out, and the tool

def check(beast, frames, contacts, worst):
    """What is wrong with how an animal moves, measured on its bones in the scene. A list of sentences."""
    rig, scene, found = beast.rig, bpy.context.scene, []
    keep = scene.frame_current
    slid = {}
    try:
        with skeleton.lightly(rig):
            chosen = [contacts[int(i)] for i in np.unique(np.linspace(0, len(contacts) - 1, min(len(contacts), 12)).astype(int))] if contacts else ()
            for leg, a, b, spot in chosen:
                for frame in {a, b}:
                    scene.frame_set(frame)
                    bone = rig.pose.bones["{:s} toes {:s} bone".format(*leg.split())]
                    slid[leg] = max(slid.get(leg, (0, 0)), (float((bone.head - Vector(spot)).length), frame))
    finally:
        scene.frame_set(keep)
    word = lambda leg: ("left " if leg.endswith("L") else "right ") + leg.split()[0] + " foot"
    for leg, (off, frame) in slid.items():
        if off > 0.02 * beast.height:
            found.append("the {:s} slides by {:s} m around frame {:d}".format(word(leg), number(off), frame))
    for leg, off in worst.items():
        if off > 0.05 * beast.height and leg not in slid:
            found.append("the {:s} is {:s} m away from where it should stand".format(word(leg), number(off)))
    return found


def act(args):
    """The tool ``act`` for an animal."""
    thing = find(args["name"])
    if args.get("poses"):
        raise ToolError("poses are for people. For an animal give motion: {:s}".format(", ".join(MOTIONS)))
    kind = args.get("motion")
    if kind not in MOTIONS:
        raise ToolError("an animal can {:s}".format(", ".join(MOTIONS)))
    for key, low, high in (("times", 0, 100), ("seconds", 0.1, 600)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    rig, fresh = give(thing, args.get("joints"))
    before = max((row[1] for row in _acts(rig) if len(row) > 3), default=None)
    first = int(args.get("first_frame", before if before is not None and kind != 'ALIVE' else 1))
    beast, said = Beast(rig), []
    contacts, worst = [], {}
    if args.get("together"):
        scene.frame_set(first)
        said.append(_wear(beast, [find(name) for name in args["together"]]))
    whole = kind not in {'LOOK', 'ALIVE'}
    if whole:
        again = [row for row in _acts(rig) if len(row) > 3 and row[0] == first and row[2] == kind]
        between = [row for row in _acts(rig) if len(row) > 3 and row not in again and row[1] > first + 1]
        if between:
            row = max(between, key=lambda row: row[1])
            raise ToolError("at frame {:d} it still is busy: {:s} lasts to frame {:d}. Begin there, or leave first_frame out".format(first, row[2], row[1]))
        kept = [row for row in _acts(rig) if row not in again]
        rig["aratasi_acts"] = json.dumps(kept)
        how = _state(beast, first)[3]
        if (kind in GOING or kind == 'TURN') and how != 'STAND':
            up = _down(beast, 'STAND', {}, first)
            kept.append([first, up[0], 'STAND', list(up[5])])
            rig["aratasi_acts"] = json.dumps(kept)
            said.append("it stands up first, to frame {:d}".format(up[0]))
            first = up[0]
        if kind in GOING or kind == 'TURN':
            x, y, heading, _how = _state(beast, first)
            points = [tuple(beast.into @ vector(p, "path"))[:2] for p in args.get("path") or ()]
            if "to" in args:
                points.append(tuple(beast.into @ vector(args["to"], "to"))[:2])
            facing = None
            if "at" in args:
                goal = beast.into @ vector(args["at"], "at")
                from_ = points[-1] if points else (x, y)
                facing = math.atan2(goal.x - from_[0], -(goal.y - from_[1]))
            if kind == 'TURN':
                if facing is None:
                    raise ToolError("give at, the place [x, y, z] it turns to")
                points = []
            elif not points:
                far = _speed_of(kind, beast.height) * (args.get("seconds") or 4)
                points = [(x + math.sin(heading) * far, y - math.cos(heading) * far)]
            last, words, more, contacts, worst, end = _go(beast, kind, points, facing, args.get("seconds"), first)
        else:
            last, words, more, contacts, worst, end = _down(beast, kind, args, first)
        row = [first, int(last), kind, [float(v) for v in end[:3]] + [end[3]]]
        # When its feet come down, for the sound of its steps.
        hard = {'WALK': 0.25, 'TURN': 0.15, 'TROT': 0.55, 'RUN': 0.95}.get(kind, 0)
        old = [r for r in json.loads(rig.get(STEPS, "[]")) if not first <= r[0] <= last or r[0] == first and not again]
        rig[STEPS] = json.dumps(sorted(old + [[a, hard, leg] for leg, a, _b, _spot in contacts]))
    else:
        last, words, more = (_look if kind == 'LOOK' else _alive)(beast, args, first)
        kept, row = [r for r in _acts(rig) if not (r[2] == kind and r[0] == first)], [first, int(last), kind]
    said += more
    rig["aratasi_acts"] = json.dumps((kept + [row])[-100:])
    faults = check(beast, (first, last), contacts, worst) if whole else []
    others = any(o != rig and o.animation_data and o.animation_data.action for o in scene.objects)
    scene.frame_start = min(scene.frame_start, first) if others or before is not None else first
    scene.frame_end = max(last, scene.frame_end if others else last, before or 0)
    scene.frame_set(scene.frame_start)
    if fresh:
        from .. import motion
        behind = [obj.name for obj in motion.left_behind(body(rig))]
        if behind:
            said.append("NOTE: {:s} touch it and stay behind. If it wears or carries them, call act again with together: {:s}".format(", ".join(map(one_line, behind[:20])), json.dumps(behind[:20])))
    if faults:
        said.append("WARNING: " + "; ".join(faults) + ".")
    return "{:s} {:s}, from frame {:d} to {:d}.{:s}{:s}".format(
        one_line(body(rig).name), words, first, last, " Its feet stand still while they carry it." if contacts and not faults else "", "".join("\n" + line for line in said if line))


def _wear(beast, things):
    """A collar, a saddle or a rider goes along with the bone it is nearest to."""
    rig, said = beast.rig, []
    into = rig.matrix_world.inverted()
    for obj in things:
        if obj == rig or obj == body(rig) or obj.parent == rig:
            continue
        if obj.type == 'CURVES':
            skeleton._hair(rig, body(rig), obj)
            continue
        middle = into @ (obj.matrix_world @ (sum((Vector(c) for c in obj.bound_box), Vector()) / 8))
        bone = min(rig.pose.bones, key=lambda b: skeleton._off(middle, b.head, b.tail))
        skeleton._to_bone(rig, obj, bone.name)
        said.append("{:s} goes along with the {:s}".format(one_line(obj.name), bone.name.removesuffix(" bone")))
    return "; ".join(said)
