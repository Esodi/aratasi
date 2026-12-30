# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Faces that live: lids that close over the ball of the eye, eyes that look at something, brows, cheeks and mouth.

Each part of the face has a bone. How far the lids have to go is measured on the skin itself: rays from the ball of the
eye tell where it is seen between the lids, at sixty places across it.

What a face does is kept as a list of moments (which expression from when on, when it blinks, where it looks). The saved
movement is worked out anew from that list, so a blink survives a change of expression and the other way round.
"""

import json
import math

import bpy
import numpy as np
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

from . import acting, skeleton
from .base import ToolError, one_line
from .skeleton import SIDES

TAG = "aratasi_face"  # On the skeleton: what the face does, and how far the lids go.
_EYE, _BALL = Vector((0.032, -0.0685, 1.6415)), 0.0125  # For a height of 1.75 m, as in person.py.
_OVER = 3.5  # Degrees that closed lids go beyond each other, so that no gap is left.
FARTHEST = (34.0, 26.0, 34.0)  # Degrees an eye turns to the side, up and down before the head has to go along.

# name: where it is, how far it reaches (to the side, in depth, up, down) and how strongly it holds the skin there
_SOFT = {
    "brow in": ((0.017, -0.085, 1.6645), (0.027, 0.034, 0.034, 0.0135), 0.92),
    "brow out": ((0.044, -0.070, 1.6665), (0.027, 0.034, 0.032, 0.014), 0.92),
    "cheek": ((0.038, -0.072, 1.603), (0.026, 0.034, 0.023, 0.03), 0.85),
    "mouth": ((0.0245, -0.083, 1.573), (0.0235, 0.034, 0.026, 0.026), 0.95),
    "lip top": ((0.0, -0.094, 1.579), (0.02, 0.022, 0.012, 0.0066), 0.8),
    "lip low": ((0.0, -0.092, 1.5665), (0.02, 0.022, 0.0066, 0.014), 0.8)}

# What the parts do: lids as a share of the way to closed (less than 0 is wider open); the jaw in degrees; the others in thousandths of a metre
# to the outside, forward and up.
EXPRESSIONS = {
    'NEUTRAL': {},
    'SMILE': {"mouth": (6.4, -3.4, 6.4), "cheek": (1.6, 1.2, 5.2), "lid low": 0.5, "lid top": 0.08, "brow out": (0, 0, 0.8)},
    'LAUGHING': {"mouth": (7.4, -3.6, 7.0), "cheek": (2.0, 1.6, 6.2), "lid low": 0.7, "lid top": 0.3, "brow out": (0, 0, 1.6), "lip top": (0, 0, 1.4), "jaw": 5.0},
    'SHOUTING': {"brow in": (-3.4, 1.0, -6.4), "lid top": 0.02, "lid low": 0.35, "cheek": (0.8, 0.4, 2.2), "mouth": (1.4, 0, 0.6), "lip top": (0, 0.6, 1.8), "lip low": (0, 0.8, -1.4), "jaw": 9.0},
    'SAD': {"brow in": (-1.8, 0, 7.6), "brow out": (0, 0, -3.0), "mouth": (0.6, 0, -5.6), "lid top": 0.26, "lip low": (0, 0.6, 1.2)},
    'ANGRY': {"brow in": (-4.0, 1.2, -7.6), "brow out": (0, 0, 2.4), "lid top": 0.06, "lid low": 0.4, "mouth": (-2.4, 0, -2.0), "lip top": (0, -0.4, -0.8),
              "lip low": (0, -0.4, 0.9), "cheek": (0, 0, 0.8)},
    'SURPRISED': {"brow in": (0, 0, 9.6), "brow out": (0, 0, 8.8), "lid top": -0.38, "lid low": -0.1, "mouth": (-2.4, 0.8, -0.8), "jaw": 4.5},
    'AFRAID': {"brow in": (-2.6, 0.4, 8.8), "brow out": (0, 0, 2.6), "lid top": -0.32, "lid low": 0.12, "mouth": (5.0, -2.0, -2.6), "jaw": 2.2},
    'DISGUSTED': {"brow in": (-2.4, 0.6, -5.0), "cheek": (0.6, 1.2, 4.6), "lid low": 0.5, "lid top": 0.18, "lip top": (0, 0.4, 1.8), "mouth": (1.0, 0, -2.6)},
    'TIRED': {"lid top": 0.42, "lid low": 0.06, "brow out": (0, 0, -2.0), "brow in": (0, 0, 1.2), "mouth": (0, 0, -2.2)},
    'STRAINED': {"brow in": (-3.8, 1.0, -6.4), "brow out": (-1.0, 0, -3.6), "lid top": 0.5, "lid low": 0.7, "cheek": (1.0, 1.2, 5.0), "mouth": (5.4, -2.4, 1.6),
                 "lip low": (0, -0.4, 0.8)},
    'THINKING': {"brow in": (-1.6, 0, -3.4), "brow out": (0, 0, 2.6), "lid low": 0.24, "lid top": 0.1, "mouth": (-2.8, 0.6, -0.6), "lip low": (0, 0, 0.8)}}


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


# -----------------------------------------------------------------------------
# Making the face movable

class _Skin:
    """The skin of a figure at rest, as numbers: points, and the faces near a place."""

    def __init__(self, mesh, points=None):
        count = len(mesh.polygons)
        self.points = skeleton._points(mesh) if points is None else points
        self.start, self.total = np.empty(count, np.int32), np.empty(count, np.int32)
        mesh.polygons.foreach_get("loop_start", self.start)
        mesh.polygons.foreach_get("loop_total", self.total)
        self.corner = np.empty(len(mesh.loops), np.int32)
        mesh.loops.foreach_get("vertex_index", self.corner)

    def near(self, place, radius):
        """A tree of the faces around ``place``."""
        mine = np.linalg.norm(self.points - np.array(place), axis=1) < radius
        faces = np.flatnonzero(mine[self.corner[self.start]])
        used = [self.corner[a:a + n] for a, n in zip(self.start[faces], self.total[faces])]
        if not used:
            return None
        known, where = np.unique(np.concatenate(used), return_inverse=True)
        cuts = np.cumsum([len(u) for u in used])[:-1]
        return BVHTree.FromPolygons(self.points[known].tolist(), [part.tolist() for part in np.split(where, cuts)])


def _seen(tree, centre, ball, across, angles, reach=0.7):
    """Which places of the ball are not covered by skin nearer than ``reach`` balls: a table of places across and angles up."""
    found = np.zeros((len(across), len(angles)), bool)
    for i, x in enumerate(across):
        if abs(x) > ball * 0.985:
            continue
        out = math.sqrt(ball * ball - x * x)
        for j, angle in enumerate(angles):
            way = Vector((0.0, -math.cos(angle), math.sin(angle)))
            found[i, j] = tree.ray_cast(centre + Vector((x, 0, 0)) + way * (out + ball * 0.004), way, ball * reach)[0] is None
    return found


def _opening(tree, centre, ball):
    """Between the lids: places across the eye, and the angles at which the upper and the lower lid begin there."""
    across = np.linspace(-1.2, 1.2, 61) * ball
    angles = np.radians(np.arange(48, -49, -1.0))
    seen = _seen(tree, centre, ball, across, angles)
    top, low = np.full(len(across), np.nan), np.full(len(across), np.nan)
    middle = len(across) // 2
    for way in (1, -1):  # From the middle to each corner, as far as it hangs together: the hollow beside the nose is something else.
        last = None
        for i in range(middle, len(across) if way > 0 else -1, way):
            open_ = np.flatnonzero(seen[i])
            runs = np.split(open_, np.flatnonzero(np.diff(open_) > 1) + 1) if len(open_) else []
            if last is None:
                run = min(runs, key=lambda r: abs(angles[r].mean()), default=None)
            else:
                run = max(runs, key=lambda r: len(np.intersect1d(r, last)), default=None)
                if run is not None and (not len(np.intersect1d(run, last)) or len(run) > len(last) + 12):
                    run = None
            if run is None:
                if last is not None:
                    break
                continue
            last = run
            top[i], low[i] = math.degrees(angles[run[0]]) + 0.5, math.degrees(angles[run[-1]]) - 0.5
    known = ~np.isnan(top)
    if known.sum() < 12:
        return None
    middle = np.interp(across, across[known], ((top + low) / 2)[known])
    top, low = np.where(known, top, middle), np.where(known, low, middle)
    return across, top, low


def _bump(p, centre, reach, strength):
    off = p - np.array(centre)
    up = np.where(off[:, 2] > 0, reach[2], reach[3])
    far = np.sqrt((off[:, 0] / reach[0]) ** 2 + (off[:, 1] / reach[1]) ** 2 + (off[:, 2] / up) ** 2)
    return strength * _smooth(1 - far)


def _share(angle, whole):
    """How much a bone turned by ``whole`` must hold a point, so that it turns by ``angle``."""
    a, b = np.radians(angle), np.radians(np.maximum(whole - angle, 0))
    return np.sin(a) / np.maximum(np.sin(a) + np.sin(b), 1e-9)


def _holds(figure, scale):
    """What each bone of the face holds, as ``{bone: weight of each point near it}``, and how far the lids go."""
    skin = _Skin(figure.data)
    p = skin.points / scale
    front = np.flatnonzero((p[:, 1] < -0.02) & (p[:, 2] > 1.53) & (p[:, 2] < 1.72) & (np.abs(p[:, 0]) < 0.085))
    q = p[front]
    held, ways = {}, {}
    for side, sign in (("L", 1.0), ("R", -1.0)):
        own = q * np.array((sign, 1, 1))
        for name, (centre, reach, strength) in _SOFT.items():
            if centre[0]:
                held["{:s}.{:s}".format(name, side)] = _bump(own, centre, reach, strength)
        centre = Vector((_EYE.x * sign, _EYE.y, _EYE.z)) * scale
        found = _opening(skin.near(centre, 0.034 * scale), centre, _BALL * scale)
        if found is None:
            raise ToolError("the eyes of {:s} are not where they were made, so its lids cannot close".format(one_line(figure.name)))
        across, top, low = found
        gap = top - low
        kernel = np.exp(-0.5 * (np.arange(-4, 5) / 1.4) ** 2)
        kernel /= kernel.sum()

        def spread(values, kernel=kernel):  # A little beyond the corners of the eye, and smooth.
            wide = np.max([np.roll(values, i) for i in (-1, 0, 1)], axis=0)
            return np.maximum(np.convolve(wide, kernel, mode="same"), values)
        over = _OVER * np.clip(gap / 8, 0, 1)
        meet = low + 0.2 * gap
        shut, lift = spread(top - meet + over), spread(meet - low + over * 0.4)
        off = own * np.array((1, 1, 1)) - np.array(_EYE)
        x = off[:, 0] * sign * scale
        out, angle = np.hypot(off[:, 1], off[:, 2]), np.degrees(np.arctan2(off[:, 2], -off[:, 1]))
        by = {key: np.interp(x, across, values) for key, values in (("top", top), ("low", low), ("meet", meet), ("shut", shut), ("lift", lift))}
        close = (off[:, 1] < 0.002) * (1 - _smooth((out - 0.0165) / 0.0065)) * (np.abs(x) < across[-1])
        above = close * (angle >= by["meet"]) * (1 - _smooth((angle - by["top"] - 5) / 30))
        below = close * (angle < by["meet"]) * (1 - _smooth((by["low"] - 5 - angle) / 24))
        whole = float(shut.max()), float(lift.max())
        held["lid top." + side] = _share(by["shut"] * above, whole[0])
        held["lid low." + side] = _share(by["lift"] * below, whole[1])
        ways[side] = whole
    for name in ("lip top", "lip low"):
        centre, reach, strength = _SOFT[name]
        held[name] = _bump(q, centre, reach, strength)
    # The lids come first; the rest shares what is left.
    lids = sum(held[name] for name in held if name.startswith("lid"))
    rest = [name for name in held if not name.startswith("lid")]
    total = sum(held[name] for name in rest)
    shrink = np.where(total > 1e-9, np.minimum(1.0, 0.96 / np.maximum(total, 1e-9)), 1.0) * (1 - np.clip(lids, 0, 1))
    for name in rest:
        held[name] = held[name] * shrink
    return front, held, ways


def _bones(rig, scale):
    data = rig.data
    lean = Vector((0, -1, 0)) * 0.016 * scale
    with skeleton._only(rig):
        bpy.ops.object.mode_set(mode='EDIT')
        for side, sign in (("L", 1.0), ("R", -1.0)):
            eye = Vector((_EYE.x * sign, _EYE.y, _EYE.z)) * scale
            places = [(name + "." + side, eye) for name in ("eye", "lid top", "lid low")]
            places += [(name + "." + side, Vector((c[0] * sign, c[1], c[2])) * scale) for name, (c, _r, _s) in _SOFT.items() if c[0]]
            for name, place in places:
                new = data.edit_bones.new(name)
                new.head, new.tail = place, place + lean * (0.7 if not name.startswith("lid") else 0.9)
        for name in ("lip top", "lip low"):
            new = data.edit_bones.new(name)
            new.head = Vector(_SOFT[name][0]) * scale
            new.tail = new.head + lean * 0.5
        for bone in data.edit_bones:
            if skeleton.on_face(bone.name):
                bone.parent, bone.use_deform = data.edit_bones["head"], not bone.name.startswith("eye")
                bone.align_roll(Vector((0, 0, 1)))
        bpy.ops.object.mode_set(mode='OBJECT')
    for bone in rig.pose.bones:
        if skeleton.on_face(bone.name):
            bone.rotation_mode = 'QUATERNION'


def _hold(figure, front, held):
    """Write the weights, and take as much from what held these points before."""
    points = figure.data.vertices
    taken = np.clip(sum(held.values()), 0, 1)
    before = {}
    for index, share in zip(front[taken > 0.0005].tolist(), taken[taken > 0.0005].tolist()):
        for one in points[index].groups:
            before.setdefault(one.group, []).append((index, one.weight * (1 - share)))
    groups = figure.vertex_groups
    fresh = {}
    for name, weight in held.items():
        fresh[groups.get(name) or groups.new(name=name)] = [(i, w) for i, w in zip(front.tolist(), weight.tolist()) if w > 0.0005]
    fresh.update({groups[number]: pairs for number, pairs in before.items()})
    for group, pairs in fresh.items():
        if not pairs:
            continue
        index, value = np.array([i for i, _w in pairs]), np.round(np.array([w for _i, w in pairs]) * 400) / 400
        order = np.argsort(value, kind="stable")
        cuts = np.flatnonzero(np.diff(value[order])) + 1
        for part in np.split(order, cuts):
            group.add(index[part].tolist(), float(value[part[0]]), 'REPLACE')


def give(rig):
    """Bones for the face of a figure, if it has none yet."""
    if TAG in rig:
        return json.loads(rig[TAG])
    figure = skeleton.body(rig)
    if figure is None:
        raise ToolError("only a figure made with add_person has a face that can move")
    from . import likeness
    with likeness.as_made(figure):
        return _given(rig, figure)


def _given(rig, figure):
    scale = float(figure.get("aratasi_scale", 1.0))
    keep = skeleton._at_rest(rig)
    try:
        front, held, ways = _holds(figure, scale)
        _bones(rig, scale)
        _hold(figure, front, held)
        for side, sign in (("L", 1.0), ("R", -1.0)):
            eye = figure.matrix_world @ (Vector((_EYE.x * sign, _EYE.y, _EYE.z)) * scale)
            for child in list(rig.children):
                if child.type == 'MESH' and "eye" in child.name.lower() and (child.matrix_world.translation - eye).length < 0.004 * scale:
                    skeleton._to_bone(rig, child, "eye." + side)
        kept = {"ways": ways, "faces": [], "blinks": [], "looks": []}
        rig[TAG] = json.dumps(kept)
        for child in list(rig.children):
            if child.type == 'CURVES' and child.parent_bone == "head":
                skeleton._hair(rig, figure, child)
    finally:
        skeleton._put_back(rig, keep)
    return kept


# -----------------------------------------------------------------------------
# What a face does

def _level(kept, frames, rate):
    """How far each part has gone for the expressions, for every frame: ``{part: rows of three}``; lids use the first."""
    parts = sorted({part for told in EXPRESSIONS.values() for part in told})
    now = {part: np.zeros((len(frames), 3)) for part in parts}
    for first, kind, strength, comes in sorted(kept["faces"], key=lambda f: f[0]):
        share = _smooth((frames - first) / max(comes * rate, 1.0))[:, None]
        for part in parts:
            goal = EXPRESSIONS[kind].get(part, 0.0)
            goal = np.array(goal if isinstance(goal, tuple) else (goal, 0, 0), float) * strength
            now[part] = now[part] + (goal - now[part]) * share
    return now


def _blinking(kept, frames, rate, side):
    """How far a blink has closed the lids, from 0 to 1."""
    shut = np.zeros(len(frames))
    for at, which, slow in kept["blinks"]:
        if which not in {"BOTH", side}:
            continue
        since = (frames - at) / rate
        shut = np.maximum(shut, np.where(since <= 0, _smooth(1 + since / (0.1 * slow)), _smooth(1 - (since - 0.03 * slow) / (0.21 * slow))))
    return shut


def _directions(rig, kept, frames, rate):
    """Where the eyes look, as degrees to its left and up, for every frame, and what could not be reached."""
    turned = np.zeros((len(frames), 2, 2))  # frame, eye, (left, up)
    beyond = 0.0
    looks = sorted(kept["looks"], key=lambda l: l[0])
    if not looks:
        return turned, beyond
    from . import likeness
    eyes = [likeness.eye(skeleton.body(rig), sign)[0] for sign in (1.0, -1.0)]
    scene, view = bpy.context.scene, bpy.context.view_layer
    aimed = [look for look in looks if look[1] in {"AT", "THING"}]
    heads, things = {}, {}
    if aimed:
        keep = scene.frame_current
        first = min(look[0] for look in aimed)
        with skeleton.lightly(rig), acting.out_of_sight([o for o in rig.children_recursive if o.type in {'MESH', 'CURVES'}]):
            for i, frame in enumerate(frames):
                if frame < first:
                    continue
                scene.frame_set(int(frame))
                view.update()
                head = rig.pose.bones["head"]
                heads[i] = (rig.matrix_world @ head.matrix @ rig.data.bones["head"].matrix_local.inverted()).inverted()
                for _f, kind, what, _s in aimed:
                    if kind == "THING" and scene.objects.get(what) is not None:
                        things[i, what] = _middle(scene.objects[what])
        scene.frame_set(keep)
    limits = np.array(FARTHEST)
    for number, (first, kind, what, seed) in enumerate(looks):
        until = looks[number + 1][0] if number + 1 < len(looks) else np.inf
        mine = np.flatnonzero((frames >= first) & (frames < until))
        wander = _wander(mine, rate, seed, 3.0 if kind == "WANDER" else 0.35)
        for i, (aside, up) in zip(mine.tolist(), wander):
            for e in range(2):
                left, high = 0.0, 0.0
                if kind in {"AT", "THING"} and i in heads:
                    place = things.get((i, what)) if kind == "THING" else Vector(what)
                    if place is not None:
                        way = heads[i] @ place - eyes[e]
                        left, high = math.degrees(math.atan2(way.x, -way.y)), math.degrees(math.atan2(way.z, math.hypot(way.x, way.y)))
                beyond = max(beyond, abs(left) - limits[0], high - limits[1], -high - limits[2])
                turned[i, e] = np.clip(left, -limits[0], limits[0]) + aside, np.clip(high, -limits[2], limits[1]) + up
    # An eye jumps, but not in no time: a wide jump takes about a tenth of a second.
    smooth = turned.copy()
    if rate >= 20:
        smooth[1:-1] = turned[1:-1] * 0.7 + turned[:-2] * 0.3
    return smooth, beyond


def _middle(obj):
    from .. import motion
    if obj.type == 'ARMATURE' and "head" in obj.pose.bones:
        return obj.matrix_world @ obj.pose.bones["head"].center
    rig = skeleton.of(obj)
    if rig is not None and skeleton.body(rig) == obj:
        return _middle(rig)
    low, high = motion._bounds(obj)
    return (low + high) / 2


def _wander(mine, rate, seed, wide):
    """Eyes never rest: they jump by a few degrees and stay for a moment, in no fixed time."""
    chance = np.random.default_rng(int(seed))
    rows, now, left = [], (0.0, 0.0), 0
    for _ in range(len(mine)):
        if left <= 0:
            far = chance.random() < 0.3
            now = tuple(chance.normal(0, wide * (1.6 if far else 0.45)) * by for by in (1.0, 0.55))
            left = rate * float(chance.uniform(0.35, 2.2))
        rows.append(now)
        left -= 1
    return rows


def _around(rig, name, turned):
    """A turn in the figure's own directions, as it is saved for a bone."""
    rest = rig.data.bones[name].matrix_local.to_quaternion()
    return (rest.inverted() @ turned @ rest)[:]


def rebuild(rig, kept, last):
    """Work out the saved movement of the face anew, up to frame ``last``. Returns how many degrees the eyes fall short."""
    scene = bpy.context.scene
    rate = scene.render.fps / scene.render.fps_base
    scale = float(skeleton.body(rig).get("aratasi_scale", 1.0))
    lines = [(row[1], row[3]) for row in kept.get("said", ()) if row[3]] if "jaw" in rig.data.bones else []
    starts = [f[0] for f in kept["faces"]] + [b[0] - 5 for b in kept["blinks"]] + [look[0] for look in kept["looks"]] + [line[0] - 0.4 * rate for line in lines]
    ends = [f[0] + f[3] * rate + 1 for f in kept["faces"]] + [b[0] + 0.24 * b[2] * rate + 1 for b in kept["blinks"]] + [line[0] + (line[1][-1][1] + 0.4) * rate for line in lines]
    first = int(min(starts, default=1)) - 1
    first = max(first, scene.frame_start)
    frames = np.arange(first, max(int(max([last, *ends])), first) + 1)
    if len(frames) > 60_000:
        raise ToolError("that is too long for one face")
    bag = acting._bag(rig)
    for curve in [c for c in bag.fcurves if skeleton.on_face(acting._bone_of(c))] if bag is not None else ():
        bag.fcurves.remove(curve)
    level = _level(kept, frames, rate)
    looks, beyond = _directions(rig, kept, frames, rate)
    for e, side in enumerate(SIDES):
        sign = 1.0 if side == "L" else -1.0
        shut, lift = kept["ways"][side]
        blink = _blinking(kept, frames, rate, side)
        down = -looks[:, e, 1]  # The upper lid goes along when the eye looks down or up.
        top = np.clip(level["lid top"][:, 0] + np.where(down > 0, down * 0.016, down * 0.01), -0.45, 1.0)
        low = np.clip(level["lid low"][:, 0] - np.maximum(down, 0) * 0.012, -0.6, 1.0)
        top, low = top + (1 - top) * blink, low + (1 - low) * blink
        x = Vector((1, 0, 0))
        acting._save(rig, "lid top." + side, "rotation_quaternion", frames, [_around(rig, "lid top." + side, Quaternion(x, math.radians(shut * v))) for v in top])
        acting._save(rig, "lid low." + side, "rotation_quaternion", frames, [_around(rig, "lid low." + side, Quaternion(x, -math.radians(lift * v))) for v in low])
        acting._save(rig, "eye." + side, "rotation_quaternion", frames, [
            _around(rig, "eye." + side, Quaternion((0, 0, 1), math.radians(a)) @ Quaternion(x, -math.radians(b))) for a, b in looks[:, e]])
        for name in ("brow in", "brow out", "cheek", "mouth"):
            _shift(rig, name + "." + side, frames, level[name] * np.array((sign, -1, 1)) * scale / 1000)
    for name in ("lip top", "lip low"):
        _shift(rig, name, frames, level[name] * np.array((0, -1, 1)) * scale / 1000)
    if "jaw" in rig.data.bones:
        from . import mouth
        now, _shut = mouth.level(lines, frames, rate)
        calm = 1 - now["speaks"][:, :1]
        jaw = level["jaw"][:, 0] * calm[:, 0] + now["jaw"][:, 0]
        acting._save(rig, "jaw", "rotation_quaternion", frames, [_around(rig, "jaw", Quaternion((1, 0, 0), math.radians(v))) for v in jaw])
        acting._save(rig, "tongue", "rotation_quaternion", frames, [_around(rig, "tongue", Quaternion((1, 0, 0), -math.radians(v))) for v in now["tongue"][:, 2]])
        _shift(rig, "tongue", frames, now["tongue"] * np.array((0, -1, 0)) * scale / 1000)
        for name, sign in (("mouth.L", 1), ("mouth.R", -1), ("cheek.L", 1), ("cheek.R", -1), ("lip top", 0), ("lip low", 0)):
            part = name.partition(".")[0]
            table = (level[part] * (0.35 + 0.65 * calm if part.startswith("lip") else 1.0) + now.get(part, 0.0)) * np.array((sign, -1, 1)) * scale / 1000
            for bone in (name, mouth.twin(name)):
                _shift(rig, bone, frames, table)
    rig[TAG] = json.dumps(kept)
    return beyond


def _shift(rig, name, frames, table):
    into = np.array(rig.data.bones[name].matrix_local.to_3x3())
    acting._save(rig, name, "location", frames, table @ into)


# -----------------------------------------------------------------------------
# Measuring it

def uncovered(rig, frame):
    """The share of what is seen of each eye at rest that is still seen at a frame: 0 is closed."""
    from . import likeness
    figure = skeleton.body(rig)
    scale = float(figure.get("aratasi_scale", 1.0))
    scene = bpy.context.scene
    keep = scene.frame_current
    scene.frame_set(int(frame))
    points = acting._skin_at(rig, frame)
    rest, skin = _Skin(figure.data), _Skin(figure.data, np.asarray(points, float))
    head = rig.pose.bones["head"].matrix @ rig.data.bones["head"].matrix_local.inverted()
    back = np.array(head.inverted())
    skin.points = skin.points @ back[:3, :3].T + back[:3, 3]
    found = []
    for sign in (1.0, -1.0):
        centre, ball = likeness.eye(figure, sign)
        places = np.linspace(-0.9, 0.9, 37) * ball, np.radians(np.arange(30, -31, -2.0))
        # Seen from outside: skin further away covers the ball as well, such as the fold above a closed lid.
        open_, now = (_seen(one.near(centre, 0.05 * scale), centre, ball, *places, 3.2) for one in (rest, skin))
        found.append(float((now & open_).sum()) / max(float(open_.sum()), 1.0))
    scene.frame_set(keep)
    return found
