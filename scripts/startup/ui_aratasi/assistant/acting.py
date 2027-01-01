# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Figures that walk, run, sit, wave and take any pose.

A walk is planned like a real one: first the footprints on the ground, up steps and round corners;
then the feet from print to print; then the hips as high as both legs reach; then the arms against
the legs. A foot that stands is held at one place, so it cannot slide.

Everything is worked out for every frame. Only the frames that are needed to stay within a fraction
of a millimetre of that are saved, so that a person can still change the movement by hand.
"""

import json
import math

import bpy
import numpy as np
from bpy_extras import anim_utils
from mathutils import Matrix, Quaternion, Vector

from .. import stages
from . import skeleton, wardrobe
from .base import ToolError, find, one_line, out_of_sight, rounded, soft, vector
from .skeleton import SIDES

WHOLE = ('WALK', 'RUN', 'TURN', 'JUMP', 'SIT', 'STAND', 'CROUCH', 'BOW')
PARTLY = ('WAVE', 'NOD', 'SHAKE_HEAD', 'LOOK', 'POINT', 'REACH', 'BREATHE')
MOTIONS = WHOLE + PARTLY
JOINTS = {"HIPS": "hips", "SPINE": "spine", "CHEST": "chest", "NECK": "neck", "HEAD": "head"}
for _side, _word in (("L", "LEFT"), ("R", "RIGHT")):
    JOINTS.update({_word + "_SHOULDER": "upper arm." + _side, _word + "_ELBOW": "forearm." + _side, _word + "_WRIST": "hand." + _side,
                   _word + "_FINGERS": "fingers." + _side, _word + "_FOOT": "step." + _side, _word + "_TOES": "toes." + _side})
PLACES = ("LEFT_HAND", "RIGHT_HAND", "LEFT_FOOT", "RIGHT_FOOT", "HIPS")
_UPPER = ("spine", "chest", "neck", "head", *(part + "." + side for side in SIDES for part in ("shoulder", "upper arm", "forearm", "hand", "fingers")))
_X = Vector((1, 0, 0))
_STEP_UP = 0.2  # Of the height: what is higher is no step, but something in the way.


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


def _through(x, y, at):
    """A smooth line through points that never swings beyond them."""
    x, y, at = np.asarray(x, float), np.asarray(y, float), np.asarray(at, float)
    if len(x) < 2:
        return np.full_like(at, y[0])
    h, d = np.diff(x), np.diff(y) / np.diff(x)
    m = np.zeros(len(x))
    same = d[:-1] * d[1:] > 0
    w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
    with np.errstate(divide='ignore', invalid='ignore'):
        m[1:-1] = np.where(same, (w1 + w2) / (w1 / d[:-1] + w2 / d[1:]), 0.0)
    i = np.clip(np.searchsorted(x, at, side='right') - 1, 0, len(h) - 1)
    t = np.clip((at - x[i]) / h[i], 0, 1)
    a, b = y[i], y[i + 1]
    return a + (b - a) * (3 * t ** 2 - 2 * t ** 3) + h[i] * (m[i] * (t ** 3 - 2 * t ** 2 + t) + m[i + 1] * (t ** 3 - t ** 2))


def _ahead(heading):
    return Vector((math.sin(heading), -math.cos(heading), 0.0))


def _heading(direction):
    return math.atan2(direction[0], -direction[1])


def _near(angle, other):
    """``angle`` said as the one that is nearest to ``other``: nobody turns the long way round."""
    return other + math.remainder(angle - other, math.tau)


# -----------------------------------------------------------------------------
# Saved values

def _bag(rig):
    animation = rig.animation_data
    if animation is None or animation.action is None or animation.action_slot is None:
        return None
    return anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)


def _path(bone, what):
    return 'pose.bones["{:s}"].{:s}'.format(bone, what)


def _bone_of(curve):
    """The name of the bone that a saved movement belongs to, or nothing."""
    parts = curve.data_path.split('"')
    return parts[1] if len(parts) > 2 else ""


def _sample(rig, bone, what, frames):
    """What is saved, or stands, for a bone at each of ``frames``."""
    now = getattr(rig.pose.bones[bone], what)
    table = np.tile(np.array(now[:], float), (len(frames), 1))
    bag = _bag(rig)
    for i in range(table.shape[1]):
        curve = bag.fcurves.find(_path(bone, what), index=i) if bag is not None else None
        if curve is not None and len(curve.keyframe_points):
            table[:, i] = [curve.evaluate(f) for f in frames]
    if what == "rotation_quaternion":
        table /= np.maximum(np.linalg.norm(table, axis=1, keepdims=True), 1e-9)
    return table


def _needed(frames, table, allowed):
    """Which frames have to be saved so that straight lines between them stay within ``allowed`` of all others."""
    keep, todo = {0, len(frames) - 1}, [(0, len(frames) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        share = ((frames[a + 1:b] - frames[a]) / (frames[b] - frames[a]))[:, None]
        off = np.abs(table[a + 1:b] - (table[a] + (table[b] - table[a]) * share)).max(axis=1)
        worst = int(off.argmax())
        if off[worst] > allowed:
            middle = a + 1 + worst
            keep.add(middle)
            todo += [(a, middle), (middle, b)]
    return sorted(keep)


def _save(rig, bone, what, frames, table, *, soft=False):
    """Replace what was saved for a bone from the first to the last of ``frames``."""
    frames, table = np.asarray(frames, float), np.array(table, float)
    if what == "rotation_quaternion":
        before = _sample(rig, bone, what, [frames[0] - 1])[0]
        for row in table:
            if row.dot(before) < 0:
                row *= -1
            before = row
    if soft:
        chosen = list(range(len(frames)))
    else:
        chosen = _needed(frames, table, 0.0002 * rig["aratasi_height"] if what == "location" else 0.0004)
    bag = _bag(rig)
    if bag is None:
        rig.pose.bones[bone].keyframe_insert(what, frame=frames[0])
        bag = _bag(rig)
    # What did not move so far stood still until now. Without a word about that it would take its first new place from the beginning on.
    started = any(c.keyframe_points[0].co.x < frames[0] - 0.5 for c in bag.fcurves if len(c.keyframe_points) and not skeleton.on_face(_bone_of(c)))
    stood = getattr(rig.pose.bones[bone], what)[:] if started else ()
    for i in range(table.shape[1]):
        path = _path(bone, what)
        curve = bag.fcurves.find(path, index=i) or bag.fcurves.new(path, index=i, group_name=bone)
        rows = [(p.co.x, p.co.y, p.interpolation) for p in curve.keyframe_points if not frames[0] - 0.5 < p.co.x < frames[-1] + 0.5]
        if started and not len(curve.keyframe_points):
            rows.append((frames[0] - 1, stood[i], 'LINEAR'))
        rows += [(frames[k], table[k, i], 'BEZIER' if soft else 'LINEAR') for k in chosen]
        rows.sort()
        curve.keyframe_points.clear()
        curve.keyframe_points.add(len(rows))
        curve.keyframe_points.foreach_set("co", [v for row in rows for v in row[:2]])
        for point, row in zip(curve.keyframe_points, rows):
            point.interpolation = row[2]
            point.handle_left_type = point.handle_right_type = 'AUTO_CLAMPED'
        curve.update()


def last_frame(rig):
    """The last frame at which something is saved for a figure, or None. The face goes its own ways."""
    bag = _bag(rig)
    found = [curve.keyframe_points[-1].co.x for curve in bag.fcurves
             if len(curve.keyframe_points) and not skeleton.on_face(_bone_of(curve))] if bag is not None else []
    return round(max(found)) if found else None


def arrives(figure):
    """The frame after which a figure walks, sits down or turns no more, or None. What comes next in a story begins there."""
    rig = skeleton.of(figure)
    rows = [row for row in json.loads(rig.get("aratasi_acts", "[]")) if row[2] in WHOLE and row[1] <= (last_frame(rig) or 0) + 1] if rig is not None else []
    return max(row[1] for row in rows) if rows else None


# -----------------------------------------------------------------------------
# The figure at one moment

class Figure:
    """A figure as it stands at a frame, and what is known of its size."""

    def __init__(self, rig, frame):
        self.rig, self.first = rig, frame
        self.careful = ()  # Motions that must not end inside a thing.
        self.height = float(rig["aratasi_height"])
        self.k = self.height / 1.8
        scene = bpy.context.scene
        self.rate = scene.render.fps / scene.render.fps_base
        bones = rig.data.bones
        self.rest = {name: bones[name].head_local.copy() for name in ("hips", "thigh.L", "thigh.R", "step.L", "step.R")}
        self.ball = {side: Vector((self.rest["step." + side].x, bones["foot." + side].tail_local.y, 0.0)) for side in SIDES}
        self.heel = {side: Vector((self.rest["step." + side].x, 0.082 * self.k, 0.0)) for side in SIDES}
        self.leg = bones["thigh.L"].length + bones["shin.L"].length
        self.at(frame)

    def at(self, frame):
        scene = bpy.context.scene
        scene.frame_set(int(frame))
        bpy.context.view_layer.update()
        self.place = self.rig.matrix_world.copy()
        self.into = self.place.inverted()
        bones = self.rig.pose.bones
        self.now = {name: skeleton.moved(self.rig, name, bones[name].matrix_basis.copy()) for name in ("hips", "step.L", "step.R")}
        self.hips = self.now["hips"] @ self.rest["hips"]
        ahead = self.now["hips"].to_3x3() @ skeleton.FACING
        if abs(ahead.z) > 0.94:  # Lying: the feet tell where it looks.
            ahead = self.now["step.L"].to_3x3() @ skeleton.FACING
        self.heading = _heading(ahead)
        self.low = min((self.now["step." + side] @ self.heel[side]).z for side in SIDES)
        self.upright = self.hips.z - self.low > 0.92 * self.rest["hips"].z and abs(ahead.z) < 0.3

    def carried(self, name):
        """How a bone has been turned altogether, in the figure's directions."""
        bone = self.rig.pose.bones[name]
        return (bone.matrix.to_3x3() @ self.rig.data.bones[name].matrix_local.to_3x3().inverted()).to_quaternion()

    def ground(self, x, y, z):
        """How high the ground is there, near the height ``z``. All in the figure's own directions."""
        origin = self.place @ Vector((x, y, z + _STEP_UP * self.height))
        down = (self.place.to_3x3() @ Vector((0, 0, -1))).normalized()
        hit, at, _normal, _index, _found, _matrix = bpy.context.scene.ray_cast(
            bpy.context.evaluated_depsgraph_get(), origin, down, distance=3 * self.height * max(self.place.to_scale()))
        return (self.into @ at).z if hit else 0.0

    def in_the_way(self, points):
        """What a figure would walk through along ``points`` (x, y, ground): names and where."""
        family = {self.rig, *self.rig.children_recursive}
        depsgraph = bpy.context.evaluated_depsgraph_get()
        found = {}
        for a, b in zip(points, points[1:]):
            step = Vector((b[0] - a[0], b[1] - a[1], 0))
            if step.length < 1e-4:
                continue
            for share in (_STEP_UP + 0.01, 0.4, 0.6, 0.85):
                origin = self.place @ Vector((a[0], a[1], a[2] + share * self.height))
                way = self.place.to_3x3() @ step
                for _ in range(8):
                    hit, at, _n, _i, thing, _m = bpy.context.scene.ray_cast(depsgraph, origin, way.normalized(), distance=way.length)
                    if not hit:
                        break
                    if thing.original not in family and not soft(thing.original):
                        found.setdefault(wardrobe.wearer(thing.original).name, at.copy())
                        break
                    way = way.normalized() * max((origin + way - at).length - 1e-3, 1e-6)
                    origin = at + way.normalized() * 1e-3
        return found


    def stands_in(self, goal, names, low=None):
        """Which of the things ``names`` is where somebody would stand, and how high it is there, or None."""
        depsgraph = bpy.context.evaluated_depsgraph_get()
        least = _STEP_UP if low is None else 0.1
        low = self.ground(goal[0], goal[1], self.low) if low is None else low
        for x, y in ((0, 0), (0.05, 0), (-0.05, 0), (0, 0.05), (0, -0.05)):
            origin = self.place @ Vector((goal[0] + x * self.height, goal[1] + y * self.height, low + 0.9 * self.height))
            hit, at, _n, _i, thing, _m = bpy.context.scene.ray_cast(depsgraph, origin, Vector((0, 0, -1)), distance=(0.9 - least) * self.height)
            if hit and wardrobe.wearer(thing.original).name in names:
                return wardrobe.wearer(thing.original), (self.into @ at).z - low
        return None


# -----------------------------------------------------------------------------
# Walking, running and turning

def _curved(points):
    """A line through all points, without corners. Returns places close to each other."""
    points = [np.array(p[:2], float) for p in points]
    kept = [points[0]]
    for p in points[1:]:
        if np.linalg.norm(p - kept[-1]) > 1e-4:
            kept.append(p)
    if len(kept) < 3:
        return np.linspace(kept[0], kept[-1], 200) if len(kept) == 2 else np.array(kept)
    ends = [2 * kept[0] - kept[1], *kept, 2 * kept[-1] - kept[-2]]
    line = []
    for p0, p1, p2, p3 in zip(ends, ends[1:], ends[2:], ends[3:]):
        t0 = 0.0
        t1 = t0 + max(np.linalg.norm(p1 - p0), 1e-6) ** 0.5
        t2 = t1 + max(np.linalg.norm(p2 - p1), 1e-6) ** 0.5
        t3 = t2 + max(np.linalg.norm(p3 - p2), 1e-6) ** 0.5
        t = np.linspace(t1, t2, 80, endpoint=False)[:, None]
        a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
        a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
        a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
        b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
        b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
        line.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    return np.concatenate([*line, kept[-1][None]])


class _Way:
    """Where the middle of a figure is and where it looks, counted in steps, and how long each step is."""

    def __init__(self, start, heading):
        self.u, self.x, self.y, self.h = [0.0], [start[0]], [start[1]], [heading]
        self.lengths = []  # Of each step.
        self.turning = []

    def turn(self, heading, most=math.radians(50)):
        goal = _near(heading, self.h[-1])
        by = goal - self.h[-1]
        count = max(1, math.ceil(abs(by) / most - 1e-6))
        for i in range(count):
            self.u.append(self.u[-1] + 1)
            self.x.append(self.x[-1])
            self.y.append(self.y[-1])
            self.h.append(self.h[-1] + by / count)
            self.lengths.append(0.0)
            self.turning.append(True)

    def walk(self, line, step, ends=None):
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        length = far[-1]
        if ends is None:
            count = max(1, round(length / step + 0.4))
            sizes = np.ones(count)
            if count > 2:
                sizes[0] = sizes[-1] = 0.72
            ends = np.concatenate([[0.0], np.cumsum(sizes) / sizes.sum() * length])
        count = len(ends) - 1
        base = self.u[-1]
        at = np.linspace(0, length, count * 24 + 1)[1:]
        x, y = np.interp(at, far, line[:, 0]), np.interp(at, far, line[:, 1])
        reach = min(0.1 * step, length / 4)
        ax, ay = np.interp(at + reach, far, line[:, 0]), np.interp(at + reach, far, line[:, 1])
        bx, by = np.interp(at - reach, far, line[:, 0]), np.interp(at - reach, far, line[:, 1])
        headings, before = [], self.h[-1]
        for dx, dy in zip(ax - bx, ay - by):
            before = _near(_heading((dx, dy)), before) if math.hypot(dx, dy) > 1e-9 else before
            headings.append(before)
        steps = np.interp(at, ends, np.arange(count + 1))
        first = self.h[-1]
        self.h += [first + (h - first) * float(_smooth(u)) for h, u in zip(headings, steps)]
        self.u += (base + steps).tolist()
        self.x += x.tolist()
        self.y += y.tolist()
        self.lengths += np.diff(ends).tolist()
        self.turning += [False] * count

    def at(self, u):
        return np.interp(u, self.u, self.x), np.interp(u, self.u, self.y), np.interp(u, self.u, self.h)


def _treads(figure, line, step):
    """
    Over even ground, None. Otherwise how far each step goes, so that every foot has a whole tread under it; and the
    height of the ground along the line.
    """
    k = figure.k
    far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    at = np.arange(0, far[-1] + 0.01 * k, 0.02 * k)
    levels, z = [], figure.low
    for s in at:
        z = figure.ground(np.interp(s, far, line[:, 0]), np.interp(s, far, line[:, 1]), z)
        levels.append(z)
    plains = [[0.0, 0.0, levels[0], levels[0]]]  # From, to, and the height at both ends.
    for s, before, now in zip(at[1:], levels, levels[1:]):
        if abs(now - before) > 0.02 * k:
            plains.append([s, s, now, now])
        plains[-1][1], plains[-1][3] = s, now
    ground = lambda s: np.interp(s, at, levels)
    if len(plains) == 1:
        return None, ground
    heel, toe = 0.075 * k, 0.215 * k
    ends, s = [0.0], 0.0
    while s < far[-1] - 0.12 * k and len(ends) < 5000:
        here = next(i for i, plain in enumerate(plains) if s <= plain[1] + 1e-6)
        goal = min(s + step, far[-1])
        there = next((i for i, plain in enumerate(plains) if goal <= plain[1] + 1e-6), len(plains) - 1)
        while there > here + 1 and abs(plains[there][2] - plains[here][3]) > 0.24 * k:
            there -= 1
        low, high = plains[there][0] + heel, plains[there][1] - toe
        if there == len(plains) - 1:
            high = max(high, far[-1])
        spot = (plains[there][0] + plains[there][1] + heel - toe) / 2 if high < low else min(max(goal, low), high)
        if there == here and spot < s + 0.12 * k:  # At the edge already: on to the next one.
            if here + 1 == len(plains):
                break
            low, high = plains[here + 1][0] + heel, plains[here + 1][1] - toe
            spot = low if high > low else (low + high) / 2
        s = max(spot, s + 0.05 * k)
        ends.append(min(s, far[-1]))
    if far[-1] - ends[-1] > 0.02 * k:
        if len(ends) > 1 and far[-1] - ends[-1] < 0.12 * k:
            ends[-1] = far[-1]
        else:
            ends.append(far[-1])
    else:
        ends[-1] = far[-1]
    return np.array(ends), ground


def _around(figure, points):
    """
    Lead a way round what stands in it. Returns the points of the way, what it goes around, and what it still goes
    through. Things are taken as the boxes around them, with room for the shoulders.
    """
    from .. import motion
    room = 0.19 * figure.height
    start, stops = np.array(figure.hips[:2], float), [np.array(p[:2], float) for p in points]
    boxes, rounded_, through = {}, [], {}

    def blocked(line):
        dense = np.concatenate([np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / (0.12 * figure.k)) + 1)) for a, b in zip(line, line[1:])])
        z, spots = figure.low, []
        for x, y in dense:
            z = figure.ground(x, y, z)
            spots.append((x, y, z))
        # Beside the middle too: shoulders are wider than a line.
        found = {}
        for off in (0.0, 0.11 * figure.height, -0.11 * figure.height):
            moved = []
            for (x0, y0, _z0), (x1, y1, z1) in zip(spots, spots[1:] + spots[-1:]):
                way = np.array((x1 - x0, y1 - y0))
                side = np.array((-way[1], way[0])) / max(np.linalg.norm(way), 1e-9) * off
                moved.append((x0 + side[0], y0 + side[1], _z0))
            for name, at in figure.in_the_way(moved).items():
                found.setdefault(name, at)
        return found

    def crosses(a, b, box):
        low, high = box
        t0, t1 = 0.0, 1.0
        for i in range(2):
            d = b[i] - a[i]
            if abs(d) < 1e-9:
                if a[i] <= low[i] + 1e-6 or a[i] >= high[i] - 1e-6:
                    return False
                continue
            u, v = sorted(((low[i] - a[i]) / d, (high[i] - a[i]) / d))
            t0, t1 = max(t0, u), min(t1, v)
        return t1 - t0 > 1e-6

    way = [start]
    for stop in stops:
        line = [way[-1], stop]
        for _ in range(6):
            found = blocked(line)
            new = [name for name in found if name not in boxes]
            if not found:
                break
            if not new:
                through.update(found)
                break
            for name in new:
                thing = bpy.context.scene.objects.get(name)
                low, high = motion._bounds(thing)
                corners = [figure.into @ Vector((x, y, low.z)) for x in (low.x, high.x) for y in (low.y, high.y)]
                a = np.array([min(c[i] for c in corners) for i in range(2)])
                b = np.array([max(c[i] for c in corners) for i in range(2)])
                inside = [bool(np.all(p > a) and np.all(p < b)) for p in (way[-1], stop)]
                if any(inside):  # A room, or a hall: it stands in the box, so that the box says nothing.
                    through[name] = found[name]
                    boxes[name] = None
                    continue
                grow = room
                for p in (way[-1], stop):  # As much room as there is to where it stands.
                    grow = min(grow, max(float(np.max(np.maximum(a - p, p - b))) - 1e-3, 0.0))
                boxes[name] = (a - grow, b + grow)
                rounded_.append(name)
            solid = [box for box in boxes.values() if box is not None]
            nodes = [way[-1], stop]
            for low, high in solid:
                nodes += [np.array((x, y)) for x in (low[0] - 1e-3, high[0] + 1e-3) for y in (low[1] - 1e-3, high[1] + 1e-3)
                          if not any(np.all(np.array((x, y)) > l + 2e-3) and np.all(np.array((x, y)) < h - 2e-3) for l, h in solid)]
            best, todo = {0: (0.0, None)}, {0}
            done = set()
            while todo:
                i = min(todo, key=lambda n: best[n][0])
                todo.discard(i)
                done.add(i)
                for j, node in enumerate(nodes):
                    if j in done or any(crosses(nodes[i], node, box) for box in solid):
                        continue
                    far = best[i][0] + float(np.linalg.norm(node - nodes[i]))
                    if j not in best or far < best[j][0]:
                        best[j] = far, i
                        todo.add(j)
            if 1 not in best:
                through.update(found)
                break
            line, i = [], 1
            while i is not None:
                line.insert(0, nodes[i])
                i = best[i][1]
        way += line[1:]
    return way[1:], rounded_, through


def _turned_foot(figure, side, print_, tilt):
    """How a foot is moved from its rest to stand on a print, on its heel or its ball, tilted by ``tilt`` (toes down)."""
    x, y, z, heading = print_
    pivot = figure.ball[side] if tilt > 0 else figure.heel[side]
    middle = figure.rest["step." + side].copy()
    middle.z = 0.0
    facing = Matrix.Rotation(heading, 4, 'Z')
    there = Vector((x, y, z)) + facing @ (pivot - middle)
    return Matrix.Translation(there) @ facing @ Matrix.Rotation(tilt, 4, 'X') @ Matrix.Translation(-pivot)


def _prints(figure, way, side, wide):
    """The places of the feet: of each step its side, x, y, height and heading. The last one brings the feet together."""
    count = len(way.lengths)
    found, z = [], figure.low
    for i in range(1, count + 2):
        u = min(i, count)
        x, y, h = (float(v) for v in way.at(u))
        narrow = wide if way.turning[u - 1] or i >= count else 0.62 * wide
        out = Vector((math.cos(h), math.sin(h), 0)) * narrow * (1 if side == "L" else -1)
        ahead = _ahead(h)
        spot = Vector((x, y, 0)) + out - ahead * (figure.rest["step.L"].y - figure.rest["hips"].y)

        def levels(shift, spot=spot, ahead=ahead, z=z):
            return [figure.ground(*(spot + ahead * (shift + part))[:2], z) for part in (0.2 * figure.k, 0.08 * figure.k, -0.055 * figure.k)]
        best = levels(0.0)
        if max(best) - min(best) > 0.05 * figure.k:
            # Half on a step: the whole foot goes where the ground is even, as near as it can.
            for shift in [s * way_ for s in np.arange(0.015, 0.31, 0.015) * figure.k for way_ in (1, -1)]:
                there = levels(shift)
                if max(there) - min(there) < 0.02 * figure.k:
                    spot, best = spot + ahead * shift, there
                    break
        z = max(best) if max(best) - min(best) > 0.05 * figure.k else sum(best) / 3
        found.append((side, spot.x, spot.y, z, h))
        side = "R" if side == "L" else "L"
    return found


def _go(figure, *how):
    """Walk, run or turn. Returns the last frame and what there is to say."""
    with out_of_sight([figure.rig, *figure.rig.children_recursive]):
        return _went(figure, *how)


def _went(figure, kind, points, facing, seconds):
    k, run = figure.k, kind == 'RUN'
    wide = figure.rest["step.L"].x
    middle = figure.hips.copy()
    natural = (0.62 if run else 0.41) * figure.height
    way = _Way(middle, figure.heading)
    said = []
    line = None
    if points:
        goal = points[-1]
        seats = {o.name for o in bpy.context.scene.objects if "aratasi_seat" in o} if kind in figure.careful else ()
        there = figure.stands_in(goal, seats, figure.low) if seats else None
        if there is None:
            points, avoided, through = _around(figure, points)
            there = figure.stands_in(goal, through) if through and kind in figure.careful else None
        if there is not None:
            thing, high = there
            named = one_line(thing.name)
            sit = "To sit down on it, call act with motion SIT and on \"{:s}\": it walks there by itself. ".format(named) if 0.12 * figure.height < high < 0.52 * figure.height else ""
            raise ToolError("{:s} stands where it is to go, so it would walk into it. Nothing was done. {:s}To stop beside it, give a place next to it".format(named, sit))
        if avoided:
            said.append("It goes around {:s}.".format(", ".join(map(one_line, avoided[:5]))))
        for name, at in list(through.items())[:3]:
            said.append("WARNING: it goes through {:s} at {!s}. Give path with points that lead around it.".format(one_line(name), rounded(at)[:2]))
        line = _curved([middle, *points])
        if len(line) < 2 or np.linalg.norm(line[-1] - line[0]) < 0.02 * k and len(points) < 2:
            line = None
    if line is None and facing is None:
        raise ToolError("it already is there; give another place in to, or a direction in at to turn to")
    if line is not None:
        away = line[min(len(line) - 1, 12)] - line[0]
        start = _near(_heading(away), way.h[-1])
        if abs(start - way.h[-1]) > math.radians(50):
            way.turn(start)
        length = float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())
        step = natural
        if seconds and not run:
            step *= max(0.6, min(1.25, (length / seconds / (0.74 * figure.height)) ** 0.42))
        ends, _ground = _treads(figure, line, step)
        way.walk(line, step, ends)
    if facing is not None:
        goal = _near(facing, way.h[-1])
        if abs(goal - way.h[-1]) > math.radians(3):
            way.turn(goal)
    count = len(way.lengths)
    lengths = np.array(way.lengths)
    lead = "L" if count and way.turning[0] and way.h[-1] > way.h[0] else "R"
    prints = _prints(figure, way, lead, wide)
    stance = 0.7 if run else 1.2  # For how much of a step a foot stays on the ground.
    tail = 0.5
    pace = (0.36 if run else 0.5) * math.sqrt(k) * (1 + 0.12 * (sum(way.turning) / max(count, 1)))
    if seconds:
        pace = seconds / (count + 1 + tail)
    total = pace * (count + 1 + tail)
    frames = np.arange(figure.first, figure.first + max(int(round(total * figure.rate)), 2) + 1)
    t = (frames - frames[0]) / figure.rate / pace  # Time, in steps.
    t *= (count + 1 + tail) / t[-1]
    strong = np.concatenate([[0.0], np.clip(lengths / natural, 0, 1.1), [0.0]])  # How far it strides at each step.
    amount = np.interp(t, np.arange(len(strong)), strong)

    # The way of the middle: over a foot when half of its time on the ground has gone.
    knots, where = [0.0], [0.0]
    for i in range(1, count + 1):
        knots.append(i)
        where.append(max(i - stance / 2 * (1.0 if i < count else 0.8), where[-1] + 0.05))
    knots.append(count + 1 + tail * 0.8)
    where.append(count)
    u = _through(knots, where, t)
    hx, hy, hh = way.at(u)
    swing = np.cos(math.pi * t)  # +1 when the leading side's other foot is in front, -1 when the leading one is.
    lead_sign = -1.0 if lead == "R" else 1.0
    yaw = -lead_sign * math.radians(7 if run else 5) * swing * amount
    sway = lead_sign * np.sin(math.pi * (t - (stance - 1) / 2)) * (0.012 if run else 0.02) * k * np.minimum(amount * 1.5, 1) * -1
    turning = np.interp(t, np.arange(count + 2), np.concatenate([[0.0], np.where(way.turning, 1.0, 0.0), [0.0]]))
    sway += lead_sign * np.sin(math.pi * t) * 0.012 * k * turning * -1

    # The feet.
    steps = {side: [None] * len(t) for side in SIDES}
    toes = {side: np.zeros(len(t)) for side in SIDES}
    ankles = {side: np.zeros((len(t), 3)) for side in SIDES}
    stands = {side: np.zeros(len(t), bool) for side in SIDES}
    lifted, landing = math.radians(48 if run else 36), math.radians(-4 if run else -19)
    contacts = []
    for side in SIDES:
        own = [(i + 1, p) for i, p in enumerate(prints) if p[0] == side]
        rest = figure.rest["step." + side]
        begun = figure.now["step." + side]
        stays = [(-1e9, None, 0.0)] + [(float(i), p[1:], float(strong[min(i, len(strong) - 1)])) for i, p in own]
        for n, (land, print_, reach) in enumerate(stays):
            leaves = None
            if n + 1 < len(stays):
                leaves = max(land + stance, 0.12) if land > -1 else max(stays[n + 1][0] - (2 - stance), 0.18 if run else 0.3)
            peels = max(leaves - 0.42 * stance, 0.0 if land < -1 else -1e9) if leaves is not None else 0.0  # Both feet are flat when it sets off.
            after = stays[n + 1][2] if n + 1 < len(stays) else 0.0
            up = lifted * max(min(after, 1.0), 0.3 if leaves is not None else 0.0)
            down = landing * min(reach, 1.0)
            flat = [None, None]
            for f, now in enumerate(t):
                if now < land or leaves is not None and now >= leaves:
                    continue
                tilt = down * (1 - float(_smooth((now - land) / (0.2 * stance)))) if land > -1 else 0.0
                rise = float(_smooth((now - peels) / (leaves - peels))) if leaves is not None else 0.0
                tilt += up * rise
                if print_ is None:
                    if rise == 0.0:
                        steps[side][f] = begun.copy()
                    else:
                        pivot = figure.ball[side]
                        steps[side][f] = begun @ Matrix.Translation(pivot) @ Matrix.Rotation(tilt, 4, 'X') @ Matrix.Translation(-pivot)
                else:
                    steps[side][f] = _turned_foot(figure, side, print_, tilt)
                toes[side][f] = max(tilt, 0.0)
                stands[side][f] = True
                if abs(tilt) < 1e-6:
                    flat = [f if flat[0] is None else flat[0], f]
            if print_ is not None and flat[0] is not None:
                contacts.append((side, int(frames[flat[0]]), int(frames[flat[1]]), print_))
            if leaves is None:
                continue
            land_next, print_next, reach_next = stays[n + 1]
            here = steps[side][max(int(np.searchsorted(t, leaves)) - 1, 0)] or begun
            pivot = figure.ball[side]
            if print_ is None:
                here = begun @ Matrix.Translation(pivot) @ Matrix.Rotation(up, 4, 'X') @ Matrix.Translation(-pivot)
            else:
                here = _turned_foot(figure, side, print_, up)
            goal = _turned_foot(figure, side, print_next, landing * min(reach_next, 1.0))
            a, b = here @ rest, goal @ rest
            turn_a, turn_b = here.to_quaternion(), goal.to_quaternion()
            clear = ((0.15 if run else 0.022) * min(reach_next, 1.0) + 0.02) * figure.height
            for f, now in enumerate(t):
                if not leaves <= now < land_next:
                    continue
                p = (now - leaves) / (land_next - leaves)
                q = 0.45 * p + 0.55 * float(_smooth(p))
                rise = b.z - a.z
                climb_ = float(_smooth(p * 1.7)) if rise > 0.03 * k else float(_smooth((p - 0.35) / 0.65)) if rise < -0.14 * k else q
                at = a.lerp(b, q)
                at.z = a.z + rise * climb_ + clear * math.sin(math.pi * p ** (0.75 if run else 0.9)) + max(rise, 0) * 0.25 * math.sin(math.pi * p)
                turn_ = turn_a.slerp(turn_b, float(_smooth(p * 1.35)))
                if run:
                    turn_ = turn_ @ Quaternion(_X, math.radians(22) * math.sin(math.pi * min(p * 1.4, 1)) * min(reach_next, 1.0))
                steps[side][f] = Matrix.Translation(at) @ turn_.to_matrix().to_4x4() @ Matrix.Translation(-rest)
                toes[side][f] = up * (1 - float(_smooth(p * 3)))
        for f in range(len(t)):
            ankles[side][f] = (steps[side][f] @ rest)[:]

    # The hips: upright, but never so high that a leg does not reach its foot.
    levels = np.concatenate([[figure.low], [p[3] for p in prints]])
    level = np.interp(u, np.arange(len(levels)), levels)
    crouch = (0.03 if run else 0.004) * figure.height * np.minimum(amount * 1.4, 1)
    if run:
        crouch = crouch - 0.011 * figure.height * np.cos(math.tau * (t - (1 + stance) / 2)) * np.minimum(amount, 1)
    high = level + figure.rest["hips"].z - crouch
    lateral = np.stack([np.cos(hh), np.sin(hh)], axis=1) * sway[:, None]
    hx, hy = hx + lateral[:, 0], hy + lateral[:, 1]
    longest = 0.9965 * figure.leg
    short = 0.0
    for side in SIDES:
        offset = figure.rest["thigh." + side] - figure.rest["hips"]
        a = hh + yaw
        jx = hx + offset.x * np.cos(a) - offset.y * np.sin(a)
        jy = hy + offset.x * np.sin(a) + offset.y * np.cos(a)
        flat = np.hypot(ankles[side][:, 0] - jx, ankles[side][:, 1] - jy)
        short = max(short, float((flat - 0.9 * longest).max()))
        most = ankles[side][:, 2] + np.sqrt(np.maximum(longest ** 2 - np.minimum(flat, 0.9 * longest) ** 2, 0)) - offset.z
        high = np.minimum(high, most)
    pad = np.pad(high, 4, mode='edge')
    lowest = np.min([pad[i:i + len(high) + 4] for i in range(5)], axis=0)
    kernel = np.array([1, 3, 4, 3, 1]) / 12
    high = np.minimum(np.convolve(lowest, kernel, mode='valid'), high)
    lean = math.radians(9 if run else 2.5) * np.minimum(amount, 1)
    roll = math.radians(2.5) * lead_sign * np.sin(math.pi * (t - (stance - 1) / 2)) * np.minimum(amount, 1)
    hips = []
    for f in range(len(t)):
        facing_ = Quaternion((0, 0, 1), hh[f] + yaw[f]) @ Quaternion(_X, lean[f] * 0.35) @ Quaternion((0, 1, 0), roll[f])
        hips.append(Matrix.Translation((hx[f], hy[f], high[f])) @ facing_.to_matrix().to_4x4() @ Matrix.Translation(-figure.rest["hips"]))

    # The upper body, against the legs.
    joints = {}
    ease = np.minimum(amount, 1)
    arm = (38 if run else 21) * ease
    for side in SIDES:
        with_lead = 1.0 if side == lead else -1.0  # The arm on the side of the leg in front is behind.
        ahead = with_lead * swing * arm
        joints["upper arm." + side] = [(2 + a + (4 if run else -4) * e, -21 + (5 if run else 1) * e, 0) for a, e in zip(ahead, ease)]
        joints["forearm." + side] = [(8 + (76 if run else 3) * e + 0.28 * max(a, 0), 0, 0) for a, e in zip(ahead, ease)]
        joints["hand." + side] = [(0, 0, 0)] * len(t)
        joints["fingers." + side] = [(14 + (44 if run else 4) * e, 0, 0) for e in ease]
        joints["shoulder." + side] = [(0, 0, 0)] * len(t)
    against = np.degrees(yaw)
    slope = np.degrees(lean)
    joints["spine"] = [(s * 0.4, -r, -a * 0.8) for s, r, a in zip(slope, np.degrees(roll) * 0.6, against)]
    joints["chest"] = [(s * 0.25, -r, -a * 0.9) for s, r, a in zip(slope, np.degrees(roll) * 0.4, against)]
    joints["neck"] = [(-s * 0.3, 0, a * 0.3) for s, a in zip(slope, against)]
    joints["head"] = [(-s * 0.6, 0, a * 0.4) for s, a in zip(slope, against)]
    _keep(figure, frames, hips, steps, toes, joints)
    if short > 0.12 * k:
        said.append("WARNING: the steps are too high or too far apart for these legs.")
    length = float(lengths.sum())
    words = []
    if length:
        words.append("{:s} {:.3g} m in {:d} steps to {!s}".format("runs" if run else "walks", length, count - sum(way.turning) + 1,
                                                                  rounded(figure.place @ Vector((way.x[-1], way.y[-1], float(levels[-1]))))))
        speed = length / total
        if not run and speed > 1.35 * figure.height:
            said.append("NOTE: {:.2g} m a second is faster than people walk; give it more seconds, or let it RUN.".format(speed))
        if run and speed < 0.8 * figure.height:
            said.append("NOTE: {:.2g} m a second is slow for running; give it fewer seconds, or let it WALK.".format(speed))
        if abs(levels[-1] - figure.low) > 0.02 * k:
            words.append("{:s} {:.3g} m".format("up" if levels[-1] > figure.low else "down", abs(levels[-1] - figure.low)))
    if any(way.turning) and (not length or facing is not None):
        words.append("turns {:.0f} degrees{:s}".format(abs(math.degrees(way.h[-1] - way.h[0])), " on the spot" if not length else ""))
    return int(frames[-1]), ", ".join(words), said, contacts


def _keep(figure, frames, hips, steps, toes, joints, *, soften=0.35):
    """Save a movement of the whole body. It goes over gently from however the figure is when it begins."""
    rig = figure.rig
    since = (np.asarray(frames, float) - frames[0]) / figure.rate
    share = _smooth(since / soften) if soften else np.ones(len(frames))

    def table(name, moves):
        values = [skeleton.basis(rig, name, move) for move in moves]
        return np.array([v.to_translation()[:] for v in values]), [v.to_quaternion() for v in values]

    def blended(turns, begun):
        return np.array([begun.slerp(turn_ if turn_.dot(begun) >= 0 else -turn_, float(s))[:] for turn_, s in zip(turns, share)])
    if hips is not None:
        was = skeleton.basis(rig, "hips", figure.now["hips"])
        places, turns = table("hips", hips)
        places += (np.array(was.to_translation()[:]) - places[0]) * (1 - share)[:, None]
        _save(rig, "hips", "location", frames, places)
        _save(rig, "hips", "rotation_quaternion", frames, blended(turns, was.to_quaternion()))
    for side in SIDES if steps is not None else ():
        name = "step." + side
        places, turns = table(name, steps[side])
        _save(rig, name, "location", frames, places)
        _save(rig, name, "rotation_quaternion", frames, np.array([v[:] for v in turns]))
        rest = rig.data.bones["toes." + side].matrix_local.to_quaternion()
        _save(rig, "toes." + side, "rotation_quaternion", frames, np.array([
            (rest.inverted() @ Quaternion(_X, -a) @ rest)[:] for a in (toes[side] if toes else np.zeros(len(frames)))]))
    for name, bends in joints.items():
        begun = Quaternion(_sample(rig, name, "rotation_quaternion", [frames[0]])[0])
        _save(rig, name, "rotation_quaternion", frames, blended([skeleton.turn(rig, name, *bend) for bend in bends], begun))


# -----------------------------------------------------------------------------
# Whole-body movements on the spot

_REST = {name: (0, 0, 0) for name in _UPPER}
_REST.update({part + "." + side: bend for part, bend in skeleton.RELAXED.items() for side in SIDES})


def _bends(figure, frames, table):
    """The turn of every joint of the upper body in each frame: from (moment, turns) to (moment, turns), gently."""
    since = (np.asarray(frames, float) - frames[0]) / figure.rate
    times = [moment for moment, _pose in table]
    joints = {}
    for name in _UPPER:
        rows = np.array([pose.get(name, _REST[name]) for _moment, pose in table], float)
        joints[name] = np.stack([_through(times, rows[:, i], since) for i in range(3)], axis=1).tolist()
    return joints


def _frames(figure, seconds):
    return np.arange(figure.first, figure.first + max(int(round(seconds * figure.rate)), 2) + 1)


def _seat(figure, thing):
    """Where to sit on something: how high, the middle of its front edge, and where it faces. In the figure's directions."""
    from .. import motion
    low, high = motion._bounds(thing)
    into = figure.into
    depsgraph = bpy.context.evaluated_depsgraph_get()
    middle = (low + high) / 2

    def top(x, y):
        origin, best = Vector((x, y, high.z + 0.1)), None
        for _ in range(12):
            hit, at, normal, _i, found, _m = bpy.context.scene.ray_cast(depsgraph, origin, (0, 0, -1), distance=high.z - low.z + 0.2)
            if not hit:
                break
            if found.original == thing or found.original in thing.children_recursive or found.original.parent == thing.parent and thing.parent:
                best = at.z if best is None else best
                break
            origin = at - Vector((0, 0, 1e-4))
        return best
    level = top(middle.x, middle.y)
    if level is not None:  # The middle may be the groove between two cushions.
        beside = [top(middle.x + a * figure.k, middle.y + b * figure.k) for a, b in ((0.08, 0), (-0.08, 0), (0, 0.08), (0, -0.08))]
        level = max([level, *(z for z in beside if z is not None and z < level + 0.08 * figure.k)])
    if level is None:
        raise ToolError("{:s} has nothing to sit on in its middle".format(one_line(thing.name)))
    size = max(high.x - low.x, high.y - low.y)
    ways = {}
    for i in range(8):
        angle = i * math.pi / 4
        way = Vector((math.sin(angle), -math.cos(angle), 0))
        edge, wall = 0.0, False
        for s in np.linspace(0, size * 0.75, 60):
            there = top(middle.x + way.x * s, middle.y + way.y * s)
            if there is None or there < level - 0.06 * figure.k:
                break
            if there > level + 0.12 * figure.k:
                wall = True
                break
            edge = float(s)
        ways[i] = (way, edge, wall)
    straight = [i for i in ways if i % 2 == 0]
    free = [i for i in straight if not ways[i][2]]
    if not free:
        raise ToolError("{:s} has walls all around; nobody can sit down on it".format(one_line(thing.name)))
    backs = [i for i in straight if ways[i][2]]
    here = (figure.place @ figure.hips) - middle

    def liking(i):
        opposite = (i + 4) % 8 in backs
        return (opposite, ways[i][0].dot(here.normalized()) if here.length > 1e-6 else 0.0)
    way, edge, _wall = ways[max(free, key=liking)]
    front = Vector((middle.x, middle.y, level)) + way * edge
    deep = edge + next((e for w, e, _x in [ways[(max(free, key=liking) + 4) % 8]]), 0.0)
    facing = _heading((into.to_3x3() @ way)[:])
    return (into @ front), facing, deep


def _sit(figure, args):
    if not args.get("on"):
        raise ToolError("say in on which object it sits down on")
    thing = find(args["on"])
    front, facing, deep = _seat(figure, thing)
    level = front.z - figure.low
    if not 0.12 * figure.height < level < 0.52 * figure.height:
        raise ToolError("the top of {:s} is {:.2g} m above the ground where the figure stands. People sit between {:.2g} and {:.2g} m; a chair is about "
                        "0.45 m high".format(one_line(thing.name), level, 0.12 * figure.height, 0.52 * figure.height))
    ahead = _ahead(facing)
    thigh = figure.rig.data.bones["thigh.L"].length
    back = min(thigh - 0.09 * figure.k, max(deep - 0.145 * figure.k, 0.12 * figure.k))  # From the front edge to the hip joints.
    stand = front + ahead * (thigh - back + 0.05 * figure.k)
    said, words = [], []
    start = figure.first
    if (Vector(stand[:2]) - Vector(figure.hips[:2])).length > 0.05 * figure.k or abs(math.remainder(facing - figure.heading, math.tau)) > 0.1:
        last, went, warned, _contacts = _go(figure, 'WALK', [stand], facing, None)
        words.append(went)
        said += warned
        figure = Figure(figure.rig, last)
    seconds = args.get("seconds") or 1.4
    frames = _frames(figure, seconds)
    since = np.linspace(0, 1, len(frames))
    down = _through([0, 0.12, 0.8, 1], [0, 0, 1, 1], since)
    goal = Vector((front.x, front.y, 0)) - ahead * back
    begin = figure.hips.copy()
    sitting = front.z + 0.088 * figure.k + (figure.rest["hips"].z - figure.rest["thigh.L"].z)
    lap = {"spine": (4, 0, 0), "chest": (2, 0, 0), "neck": (4, 0, 0), "head": (-4, 0, 0)}
    for side in SIDES:
        lap.update({"upper arm." + side: (24, -20, 0), "forearm." + side: (50, 0, 0), "hand." + side: (4, 0, 0), "fingers." + side: (14, 0, 0)})
    middle_ = dict(lap, spine=(20, 0, 0), chest=(10, 0, 0), head=(-22, 0, 0))
    joints = _bends(figure, frames, [(0, {}), (0.5 * seconds, middle_), (seconds, lap)])

    trunk = _of_trunk(skeleton.body(figure.rig))

    def settle(height):
        hips = []
        for d in down:
            at = begin.lerp(Vector((goal.x, goal.y, height)), float(d))
            at -= ahead * 0.05 * figure.k * math.sin(math.pi * float(d))
            pitch = math.radians(-8) * float(d) + math.radians(30) * math.sin(math.pi * float(d))
            turn_ = Quaternion((0, 0, 1), facing) @ Quaternion(_X, pitch)
            hips.append(Matrix.Translation(at) @ turn_.to_matrix().to_4x4() @ Matrix.Translation(-figure.rest["hips"]))
        steps = {side: [figure.now["step." + side]] * len(frames) for side in SIDES}
        _keep(figure, frames, hips, steps, None, joints)
        return _lowest_seat(figure.rig, int(frames[-1]), front, ahead, back, trunk)
    # How thick the body is below its hip joints is measured, not assumed.
    for _ in range(3):
        gap = settle(sitting) - front.z
        if abs(gap) < 0.0015 * figure.k:
            break
        sitting -= gap
    gap = settle(sitting) - front.z
    # The hands lie on the thighs, a little before the knees.
    figure.at(int(frames[-1]))
    for side in SIDES:
        thigh_ = figure.rig.pose.bones["thigh." + side]
        lies = thigh_.head.lerp(thigh_.tail, 0.72) + Vector((0, 0, 0.088 * figure.k))
        upper, fore, _short = _reached(figure, side, lies)
        _overlay(figure, frames, {"upper arm." + side: upper, "forearm." + side: fore,
                                  "fingers." + side: skeleton.turn(figure.rig, "fingers." + side, 10)}, comes=0.9 * seconds, goes=0)
    words.append("sits down on {:s}, which it touches{:s}".format(
        one_line(thing.name), "" if abs(gap) < 0.004 else " with {:+.3f} m between".format(gap)))
    figure.first = start
    return int(frames[-1]), ", then ".join(words), said, []


def _skin_at(rig, frame):
    """The points of the skin as it is at a frame, in the skeleton's directions."""
    bpy.context.scene.frame_set(frame)
    figure = skeleton.body(rig)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    seen = figure.evaluated_get(depsgraph)
    mesh = seen.to_mesh()
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    seen.to_mesh_clear()
    into = np.array(rig.matrix_world.inverted() @ figure.matrix_world)
    return points.reshape(-1, 3) @ into[:3, :3].T + into[:3, 3]


def _of_trunk(figure):
    """Which points of the skin belong to the trunk and the thighs: those that somebody sits on, not hands that hang beside a seat."""
    groups = {group.index for group in figure.vertex_groups if group.name.partition(".")[0] in {"hips", "spine", "chest", "thigh"}}
    return np.fromiter((sum(held.weight for held in vertex.groups if held.group in groups) > 0.5 for vertex in figure.data.vertices), bool, len(figure.data.vertices))


def _lowest_seat(rig, frame, front, ahead, back, trunk):
    points = _skin_at(rig, frame)
    if len(points) == len(trunk) and trunk.any():
        points = points[trunk]
    along = (points[:, 0] - front.x) * ahead.x + (points[:, 1] - front.y) * ahead.y
    over = points[(along < -0.02) & (along > -back - 0.2) & (points[:, 2] > front.z - 0.25)]
    return float(over[:, 2].min()) if len(over) else front.z


def _upright(figure, seconds=None):
    """Stand up straight, with the feet where they are."""
    seconds = seconds or (0.5 if figure.upright else 1.3)
    frames = _frames(figure, seconds)
    since = np.linspace(0, 1, len(frames))
    up = _smooth(since)
    feet = [figure.now["step." + side] @ figure.rest["step." + side] for side in SIDES]
    ahead = _ahead(figure.heading)
    over = (feet[0] + feet[1]) / 2
    goal = Vector((over.x, over.y, figure.low + figure.rest["hips"].z)) + ahead * (figure.rest["step.L"].y - figure.rest["hips"].y)
    begin, first = figure.hips.copy(), figure.now["hips"].to_quaternion()
    bow = 0.0 if figure.upright else 1.0
    hips = []
    for p, q in zip(since, up):
        at = begin.lerp(goal, float(q))
        if bow:  # First the weight goes over the feet, then up.
            along = float(_smooth(p * 1.6))
            at.x, at.y = begin.x + (goal.x - begin.x) * along, begin.y + (goal.y - begin.y) * along
            at.z = begin.z + (goal.z - begin.z) * float(_smooth((p - 0.25) / 0.75))
        turn_ = first.slerp(Quaternion((0, 0, 1), figure.heading), float(q)) @ Quaternion(_X, bow * math.radians(28) * math.sin(math.pi * min(p * 1.15, 1)))
        hips.append(Matrix.Translation(at) @ turn_.to_matrix().to_4x4() @ Matrix.Translation(-figure.rest["hips"]))
    steps = {side: [figure.now["step." + side]] * len(frames) for side in SIDES}
    lean = {"spine": (14 * bow, 0, 0), "head": (-14 * bow, 0, 0)}
    _keep(figure, frames, hips, steps, None, _bends(figure, frames, [(0, lean), (0.45 * seconds, lean), (seconds, {})]), soften=min(0.5, seconds))
    return int(frames[-1]), "stands upright" if figure.upright else "stands up", [], []


def _down(figure, kind, args):
    """Crouch and stay down, or bow and come up again."""
    ahead, times = _ahead(figure.heading), args.get("times", 1)
    each = (args.get("seconds") or (1.0 if kind == 'CROUCH' else 2.0 * times)) / (1 if kind == 'CROUCH' else times)
    frames = _frames(figure, each * (1 if kind == 'CROUCH' else times))
    since = (frames - frames[0]) / figure.rate
    hips, table = [], [(0, {})]
    if kind == 'CROUCH':
        deep = _smooth(since / each)
        low = {"spine": (18, 0, 0), "chest": (10, 0, 0), "head": (-22, 0, 0)}
        for side in SIDES:
            low.update({"upper arm." + side: (42, -14, 0), "forearm." + side: (48, 0, 0)})
        table.append((each, low))
    else:
        phase = (since / each) % 1.0
        phase[-1] = 1.0
        deep = _smooth(phase / 0.4) * (1 - _smooth((phase - 0.6) / 0.4))
        for i in range(times):
            bent = {"spine": (22, 0, 0), "chest": (10, 0, 0), "head": (10, 0, 0)}
            table += [((i + 0.4) * each, bent), ((i + 0.6) * each, bent), ((i + 1) * each, {})]
    for d in map(float, deep):
        if kind == 'CROUCH':
            shift, sink, pitch = -0.055 * figure.height * d, 0.24 * figure.height * d, math.radians(22) * d
        else:
            shift, sink, pitch = -0.06 * figure.height * d, 0.012 * figure.height * d, math.radians(38) * d
        at = figure.hips + ahead * shift - Vector((0, 0, sink))
        turn_ = Quaternion((0, 0, 1), figure.heading) @ Quaternion(_X, pitch)
        hips.append(Matrix.Translation(at) @ turn_.to_matrix().to_4x4() @ Matrix.Translation(-figure.rest["hips"]))
    steps = {side: [figure.now["step." + side]] * len(frames) for side in SIDES}
    _keep(figure, frames, hips, steps, None, _bends(figure, frames, table))
    return int(frames[-1]), "crouches down and stays down" if kind == 'CROUCH' else "bows{:s}".format("" if times == 1 else " {:d} times".format(times)), [], []


def _jump(figure, args):
    """Up as high as asked for, for as long as gravity takes, and forward if there is a place to land on."""
    height = args.get("height") or 0.2 * figure.height
    if height > 0.9 * figure.height:
        raise ToolError("nobody jumps {:.2g} m high; the best reach about {:.2g} m".format(height, 0.6 * figure.height))
    goal, words, said = None, [], []
    if "to" in args:
        goal = figure.into @ vector(args["to"], "to")
        way = Vector((goal.x - figure.hips.x, goal.y - figure.hips.y, 0))
        if way.length > 1.6 * figure.height:
            raise ToolError("{:.2g} m is too far for one jump; let it WALK or RUN nearer first".format(way.length))
        if way.length > 0.05 and abs(math.remainder(_heading(way) - figure.heading, math.tau)) > 0.15:
            last, went, warned, _c = _go(figure, 'TURN', [], _heading(way), None)
            words.append(went)
            said += warned
            figure = Figure(figure.rig, last)
    times = args.get("times", 1)
    shift = Vector((goal.x - figure.hips.x, goal.y - figure.hips.y, 0)) / times if goal is not None else Vector()
    last = figure.first
    for _ in range(times):
        ground = 0.0
        if shift.length > 1e-6:
            with out_of_sight([figure.rig, *figure.rig.children_recursive]):
                ground = figure.ground(figure.hips.x + shift.x, figure.hips.y + shift.y, figure.low + 0.1 * figure.height) - figure.low
        if ground > height:
            raise ToolError("it lands {:.2g} m higher and jumps only {:.2g} m; give a larger height".format(ground, height))
        up, fall = math.sqrt(2 * height / 9.81), math.sqrt(2 * (height - ground) / 9.81)
        crouch, push, land, rise = 0.34, 0.16, 0.16, 0.42
        marks = np.cumsum([0, crouch, push, up + fall, land, rise])
        frames = _frames(figure, marks[-1])
        t = np.linspace(0, marks[-1], len(frames))
        stand = figure.hips.z
        deep, tip = 0.13 * figure.height, 0.045 * figure.height
        z = _through([0, marks[1], marks[2]], [stand, stand - deep, stand + tip * 0.6], t)
        flying = (t > marks[2]) & (t < marks[3])
        air = t - marks[2]
        z = np.where(flying, stand + tip * 0.6 + height - 9.81 / 2 * (air - up) ** 2, z)
        after = _through([marks[3], marks[4], marks[5]], [stand + ground + tip * 0.6, stand + ground - deep * 0.8, stand + ground], t)
        z = np.where(t >= marks[3], after, z)
        along = np.clip((t - marks[2]) / (up + fall), 0, 1)
        hips, steps, toes = [], {side: [] for side in SIDES}, {side: np.zeros(len(t)) for side in SIDES}
        turn_ = Quaternion((0, 0, 1), figure.heading)
        for f, now in enumerate(t):
            bent = float(np.clip((stand + (ground if now >= marks[3] else 0) - z[f]) / deep, 0, 1)) if not flying[f] else 0.0
            at = Vector((figure.hips.x + shift.x * along[f], figure.hips.y + shift.y * along[f], z[f])) - _ahead(figure.heading) * 0.05 * figure.height * bent
            hips.append(Matrix.Translation(at) @ (turn_ @ Quaternion(_X, math.radians(26) * bent)).to_matrix().to_4x4() @
                        Matrix.Translation(-figure.rest["hips"]))
            for side in SIDES:
                base = figure.now["step." + side]
                pivot = figure.ball[side]
                heel = math.radians(38) * (float(_smooth((now - marks[2] + 0.12) / 0.12)) if now < marks[2] else
                                           1 - float(_smooth((now - marks[3]) / 0.07)) if now >= marks[3] else 1.0)
                tilt = Matrix.Translation(pivot) @ Matrix.Rotation(heel, 4, 'X') @ Matrix.Translation(-pivot)
                lift = Vector((shift.x * along[f], shift.y * along[f], 0.0))
                if flying[f]:
                    part = air[f] / (up + fall)
                    lift.z = max(z[f] - stand - tip * 0.6, 0.0) + 0.07 * figure.height * math.sin(math.pi * part)
                elif now >= marks[3]:
                    lift.z = ground
                steps[side].append(Matrix.Translation(lift) @ base @ tilt)
                toes[side][f] = heel if not flying[f] else heel * 0.3
        swung, thrown, low = {}, {}, {}
        for side in SIDES:
            swung.update({"upper arm." + side: (-48, -14, 0), "forearm." + side: (10, 0, 0)})
            thrown.update({"upper arm." + side: (118, -14, 0), "forearm." + side: (30, 0, 0)})
            low.update({"upper arm." + side: (28, -6, 0), "forearm." + side: (34, 0, 0)})
        swung.update(spine=(16, 0, 0), head=(-14, 0, 0))
        low.update(spine=(14, 0, 0), head=(-10, 0, 0))
        joints = _bends(figure, frames, [(0, {}), (marks[1], swung), (marks[2] + up * 0.5, thrown), (marks[4], low), (marks[5], {})])
        _keep(figure, frames, hips, steps, toes, joints, soften=0.2)
        last = int(frames[-1])
        figure = Figure(figure.rig, last)
    words.append("jumps {:s}{:.2g} m high{:s}".format("{:d} times ".format(times) if times > 1 else "", height,
                                                      " to {!s}".format(rounded(figure.place @ Vector((figure.hips.x, figure.hips.y, figure.low)))) if shift.length > 1e-6 else ""))
    return last, ", then ".join(words), said, []


# -----------------------------------------------------------------------------
# Movements of a part, on top of whatever the rest does

def _frame_of(along, across):
    """A turn that has ``along`` as its first direction and ``across`` as near its third as it can."""
    a = along.normalized()
    c = (across - a * across.dot(a)).normalized()
    return Matrix((a, c.cross(a), c)).transposed()


def _arm(figure, side, upper, fore):
    """How shoulder and elbow turn so that the upper arm points along ``upper`` and the forearm along ``fore``."""
    bones = figure.rig.data.bones
    arm, lower = bones["upper arm." + side], bones["forearm." + side]
    first = (arm.tail_local - arm.head_local).normalized()
    second = (lower.tail_local - lower.head_local).normalized()
    hinge = first.cross(skeleton.FACING).normalized()
    across = upper.normalized().cross(fore.normalized())
    if across.length < 0.02:  # Straight: the elbow would bend towards the front.
        across = upper.cross(skeleton.FACING if abs(upper.normalized().y) < 0.9 else Vector((0, 0, 1)))
    whole = (_frame_of(upper, across) @ _frame_of(first, hinge).transposed()).to_quaternion()
    lower_whole = (_frame_of(fore, across) @ _frame_of(second, hinge).transposed()).to_quaternion()
    parent = figure.carried("shoulder." + side)

    def saved(name, inside):
        rest = bones[name].matrix_local.to_quaternion()
        return rest.inverted() @ inside @ rest
    return saved("upper arm." + side, parent.inverted() @ whole), saved("forearm." + side, whole.inverted() @ lower_whole)


def _reached(figure, side, target, *, straight=False):
    """The two turns of an arm that bring the hand to ``target``, and how far it stays away from it."""
    rig = figure.rig
    bones = rig.data.bones
    shoulder = rig.pose.bones["upper arm." + side].head.copy()
    hand = bones["hand." + side].length + bones["fingers." + side].length * 0.6
    a, b = bones["upper arm." + side].length, bones["forearm." + side].length + hand
    way = target - shoulder
    far = max(way.length, 1e-6)
    ahead = way / far
    if straight:
        return (*_arm(figure, side, ahead, ahead), 0.0)
    span = min(max(far, abs(a - b) + 1e-3), (a + b) * 0.9995)
    out = _x_of(figure) * (1 if side == "L" else -1)
    pole = Vector((0, 0, -1)) + out * 0.45 - _front_of(figure) * 0.35
    pole = pole - ahead * pole.dot(ahead)
    if pole.length < 1e-3:
        pole = out - ahead * out.dot(ahead)
    along = (a * a - b * b + span * span) / (2 * span)
    elbow = ahead * along + pole.normalized() * math.sqrt(max(a * a - along * along, 0.0))
    return (*_arm(figure, side, elbow, ahead * span - elbow), far - span)


def _x_of(figure):
    return figure.carried("chest") @ _X


def _front_of(figure):
    return figure.carried("chest") @ skeleton.FACING


def _nearer(figure, target):
    """The side whose hand is nearer to a place."""
    return "L" if (target - figure.rig.pose.bones["chest"].head).dot(_x_of(figure)) >= 0 else "R"


def _overlay(figure, frames, turns, *, comes=0.35, goes=0.35):
    """
    Save turns of some joints on top of what is there: ``turns`` maps a bone to a turn for each frame, or to one for all.
    With ``goes`` 0 it stays; unless something follows, which it then goes over to.
    """
    rig = figure.rig
    since = (np.asarray(frames, float) - frames[0]) / figure.rate
    follows = (last_frame(rig) or 0) > frames[-1]
    share = _smooth(since / comes)
    if goes or follows:
        share = np.minimum(share, _smooth((since[-1] - since) / (goes or 0.35)))
    for bone, values in turns.items():
        base = _sample(rig, bone, "rotation_quaternion", frames)
        rows = []
        for f, s in enumerate(share):
            was = Quaternion(base[f])
            goal = values[f] if isinstance(values, list) else values
            rows.append(was.slerp(goal if goal.dot(was) >= 0 else -goal, float(s))[:])
        _save(rig, bone, "rotation_quaternion", frames, rows)


def _part(figure, kind, args):
    rig, times = figure.rig, args.get("times")
    said = []
    if kind in {'LOOK', 'POINT', 'REACH'}:
        if "at" not in args:
            raise ToolError("give at, the place [x, y, z] to {:s}".format(kind.lower()))
        target = figure.into @ vector(args["at"], "at")
        frames = _frames(figure, args.get("seconds") or 0.9)
        comes = max((frames[-1] - frames[0]) / figure.rate * 0.85, 0.05)
    if kind == 'WAVE':
        side = "L" if args.get("side") == 'LEFT' else "R"
        times = times or 3
        seconds = args.get("seconds") or 0.8 + 0.5 * times
        frames = _frames(figure, seconds)
        since = np.linspace(0, seconds, len(frames))
        swing = np.sin(math.tau * times * np.clip((since - 0.35) / max(seconds - 0.7, 0.1), 0, 1))
        out, front, up = _x_of(figure) * (1 if side == "L" else -1), _front_of(figure), Vector((0, 0, 1))
        upper = out * 0.86 + front * 0.32 + up * 0.12
        turns = {"upper arm." + side: [], "forearm." + side: []}
        for s in map(float, swing):
            a, b = _arm(figure, side, upper, up * 0.95 + out * (0.16 + 0.42 * s) + front * 0.22)
            turns["upper arm." + side].append(a)
            turns["forearm." + side].append(b)
        turns["fingers." + side] = skeleton.turn(rig, "fingers." + side, 4)
        turns["hand." + side] = skeleton.turn(rig, "hand." + side, 0, 0, 0)
        _overlay(figure, frames, turns)
        return int(frames[-1]), "waves {:d} times with the {:s} hand".format(times, "left" if side == "L" else "right"), said, []
    if kind in {'NOD', 'SHAKE_HEAD', 'BREATHE'}:
        times = times or (2 if kind != 'BREATHE' else 3)
        natural = {'NOD': 0.55, 'SHAKE_HEAD': 0.6, 'BREATHE': 3.6}[kind] * times
        frames = _frames(figure, args.get("seconds") or natural)
        phase = np.linspace(0, 1, len(frames)) * times * math.tau
        turns = {}
        parts = {'NOD': (("head", 15, 0), ("neck", 7, 0)), 'SHAKE_HEAD': (("head", 0, 30), ("neck", 0, 12)),
                 'BREATHE': (("chest", -1.8, 0), ("spine", -0.9, 0), ("neck", 1.6, 0), ("upper arm.L", 1.2, 0), ("upper arm.R", 1.2, 0))}[kind]
        for bone, forward, twist in parts:
            base = _sample(rig, bone, "rotation_quaternion", frames)
            wave = np.sin(phase) if kind == 'SHAKE_HEAD' else (1 - np.cos(phase)) / 2
            turns[bone] = [Quaternion(b) @ skeleton.turn(rig, bone, forward * float(w), 0, twist * float(w)) for b, w in zip(base, wave)]
        _overlay(figure, frames, turns, comes=0.05, goes=0.05)
        return int(frames[-1]), {'NOD': "nods {:d} times", 'SHAKE_HEAD': "shakes its head {:d} times", 'BREATHE': "breathes {:d} times"}[kind].format(times), said, []
    figure.at(int(frames[-1]))
    if kind == 'LOOK':
        eyes = rig.pose.bones["head"].head + Vector((0, 0, 0.03 * figure.k))
        way = figure.carried("chest").inverted() @ (target - eyes)
        left, down = math.degrees(_heading(way)), -math.degrees(math.atan2(way.z, math.hypot(way.x, way.y)))
        if abs(left) > 80:
            said.append("NOTE: that is {:.0f} degrees to its {:s}, further than a head turns. Let it TURN there first.".format(abs(left), "left" if left > 0 else "right"))
        left, down = max(min(left, 80), -80), max(min(down, 45), -50)
        _overlay(figure, frames, {"neck": skeleton.turn(rig, "neck", down * 0.3, 0, left * 0.35), "head": skeleton.turn(rig, "head", down * 0.7, 0, left * 0.65)},
                 comes=comes, goes=0)
        return int(frames[-1]), "looks at {!s}".format(rounded(figure.place @ target)), said, []
    side = {"LEFT": "L", "RIGHT": "R"}.get(args.get("side")) or _nearer(figure, target)
    hand, fingers = skeleton.turn(rig, "hand." + side), skeleton.turn(rig, "fingers." + side, 6 if kind == 'POINT' else 18)
    aim, shoulder = target.copy(), rig.pose.bones["upper arm." + side].head.copy()
    for attempt in range(4):
        upper, fore, off = _reached(figure, side, aim, straight=kind == 'POINT')
        if not attempt:
            short = off
        if attempt == 3 or short > 0.004:
            break
        # Hand and fingers are a little bent, so look where they really are, and aim that much beside it.
        for name, value in (("upper arm." + side, upper), ("forearm." + side, fore), ("hand." + side, hand), ("fingers." + side, fingers)):
            rig.pose.bones[name].rotation_quaternion = value
        bpy.context.view_layer.update()
        bone = rig.pose.bones["fingers." + side]
        if kind == 'POINT':
            way = (bone.tail - shoulder).rotation_difference(target - shoulder)
            aim = shoulder + way @ (aim - shoulder)
        else:
            aim += target - bone.head.lerp(bone.tail, 0.6)
    figure.at(int(frames[0]))
    word = "left" if side == "L" else "right"
    turns = {"upper arm." + side: upper, "forearm." + side: fore, "hand." + side: hand, "fingers." + side: fingers}
    _overlay(figure, frames, turns, comes=comes, goes=0)
    if kind == 'POINT':
        return int(frames[-1]), "points at {!s} with the {:s} hand".format(rounded(figure.place @ target), word), said, []
    if short > 0.004:
        said.append("WARNING: the hand stays {:.3g} m short of it. Let the figure WALK nearer, or CROUCH.".format(short))
    return int(frames[-1]), "reaches for {!s} with the {:s} hand".format(rounded(figure.place @ target), word), said, []


# -----------------------------------------------------------------------------
# Any pose

def _poses(rig, poses, offset):
    """Save the poses a model worked out itself. Joints it does not name stay as they are."""
    frames = []
    for pose in sorted(poses, key=lambda item: item["frame"]):
        frame = int(pose["frame"])
        frames.append(frame)
        figure = Figure(rig, frame)
        for place in pose.get("places") or ():
            target = figure.into @ vector(place["at"], "at")
            if place["part"] == "HIPS":
                moved = figure.now["hips"].copy()
                moved.translation += target - figure.hips
                _save(rig, "hips", "location", [frame], [skeleton.basis(rig, "hips", moved).to_translation()[:]], soft=True)
                _save(rig, "hips", "rotation_quaternion", [frame], [rig.pose.bones["hips"].rotation_quaternion[:]], soft=True)
            elif place["part"].endswith("FOOT"):
                name = "step." + ("L" if place["part"].startswith("LEFT") else "R")
                moved = figure.now[name].copy()
                sole = figure.rest[name].copy()
                sole.z = 0
                moved.translation += target - moved @ sole
                _save(rig, name, "location", [frame], [skeleton.basis(rig, name, moved).to_translation()[:]], soft=True)
                _save(rig, name, "rotation_quaternion", [frame], [rig.pose.bones[name].rotation_quaternion[:]], soft=True)
        for joint in pose.get("joints") or ():
            name = JOINTS[joint["joint"]]
            turn_ = skeleton.turn(rig, name, joint.get("forward", 0), joint.get("side", 0), joint.get("twist", 0))
            _save(rig, name, "rotation_quaternion", [frame], [turn_[:]], soft=True)
        figure.at(frame)
        for place in pose.get("places") or ():
            if place["part"].endswith("HAND"):
                side = "L" if place["part"].startswith("LEFT") else "R"
                upper, fore, _short = _reached(figure, side, figure.into @ vector(place["at"], "at"))
                for name, value in (("upper arm." + side, upper), ("forearm." + side, fore)):
                    _save(rig, name, "rotation_quaternion", [frame], [value[:]], soft=True)
    return frames


# -----------------------------------------------------------------------------
# What came out

def check(rig, frames, contacts=()):
    """What is wrong with how a figure moves, measured on its skin and bones. A list of sentences."""
    figure, scene = Figure(rig, frames[0]), bpy.context.scene
    keep, found = scene.frame_current, []
    worst = {side: (0.0, 0) for side in SIDES}
    under = (0.0, 0)
    try:
        for frame in sorted({int(f) for f in np.linspace(frames[0], frames[1], min(24, frames[1] - frames[0] + 1))}):
            figure.at(frame)
            for side in SIDES:
                off = (rig.pose.bones["foot." + side].head - rig.pose.bones["step." + side].head).length
                worst[side] = max(worst[side], (off, frame))
        for side, first, last, print_ in contacts:
            marks = []
            for frame in {first, (first + last) // 2, last}:
                figure.at(frame)
                marks.append(rig.pose.bones["foot." + side].tail.copy())
            slid = max((a - marks[0]).length for a in marks)
            if slid > 0.004 * figure.k:
                found.append("the {:s} foot slides {:.3g} m between frames {:d} and {:d}".format("left" if side == "L" else "right", slid, first, last))
        tips = []
        stands = [(first, side, print_) for side, first, _last, print_ in contacts]
        for frame, side, print_ in [stands[i] for i in sorted({int(i) for i in np.linspace(0, len(stands) - 1, min(6, len(stands)))})] if stands else ():
            points = _skin_at(rig, frame)
            near = points[np.hypot(points[:, 0] - print_[0], points[:, 1] - print_[1]) < 0.24 * figure.k]
            near = near[near[:, 2] < print_[2] + 0.06 * figure.k]
            other = rig.pose.bones["foot." + ("R" if side == "L" else "L")]
            own = rig.pose.bones["foot." + side]
            far = [np.linalg.norm(near[:, None, :] - np.array([bone.head[:], bone.tail[:]])[None], axis=2).min(axis=1) for bone in (own, other)]
            near = near[far[0] < far[1]]
            if not len(near):
                continue
            under = max(under, (print_[2] - float(near[:, 2].min()), frame))
            tip = near[((near[:, :2] - np.array(print_[:2])) @ np.array(_ahead(print_[3])[:2])).argmax()]
            tips.append((frame, side, tip, print_[2]))
        with out_of_sight([rig, *rig.children_recursive]):
            for frame, side, tip, level in tips:
                if figure.ground(float(tip[0]), float(tip[1]), level) - level > 0.05 * figure.k:
                    found.append("at frame {:d} the tip of the {:s} foot is inside the next step".format(frame, "left" if side == "L" else "right"))
    finally:
        scene.frame_set(keep)
    for side, (off, frame) in worst.items():
        if off > 0.012 * figure.k:
            found.append("the {:s} leg does not reach its foot by {:.3g} m at frame {:d}".format("left" if side == "L" else "right", off, frame))
    if under[0] > 0.012 * figure.k:
        found.append("at frame {:d} it is {:.3g} m in the ground".format(under[1], under[0]))
    return found


def act(args):
    """The tool ``act``."""
    from . import beasts
    if beasts.is_one(find(args["name"])):
        return beasts.act(args)
    if args.get("motion", 'WALK') not in MOTIONS:
        raise ToolError("{:s} is for animals from form_body. A person can {:s}".format(args["motion"], ", ".join(MOTIONS)))
    if not args.get("poses") and "motion" not in args:
        raise ToolError("give motion, such as WALK or WAVE, or poses")
    for key, low, high in (("times", 1, 100), ("seconds", 0.1, 600), ("height", 0.01, 3)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    thing = find(args["name"])
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    fresh = skeleton.of(thing) is None
    rig, said = skeleton.give(thing)
    said = [said] if said else []
    if args.get("together"):
        scene.frame_set(int(args.get("first_frame", last_frame(rig) or scene.frame_start)))
        said.append(skeleton.wear(rig, [find(name) for name in args["together"]]))
    name = one_line(skeleton.body(rig).name)
    before = last_frame(rig)
    contacts = []
    if args.get("poses"):
        frames = _poses(rig, args["poses"], 0)
        first, last = frames[0], frames[-1]
        words = "takes {:d} pose{:s} at frames {!s}".format(len(frames), "" if len(frames) == 1 else "s", frames)
    else:
        kind = args["motion"]
        first = int(args.get("first_frame", before if before is not None else 1))
        figure = Figure(rig, first)
        points = [figure.into @ vector(p, "path") for p in args.get("path") or ()]
        if "to" in args:
            points.append(figure.into @ vector(args["to"], "to"))
        facing = None
        if "at" in args and kind in {'WALK', 'RUN', 'TURN'}:
            goal = points[-1] if points else figure.hips
            way = (figure.into @ vector(args["at"], "at")) - goal
            facing = _heading(way) if math.hypot(way.x, way.y) > 1e-3 else None
        if kind in {'WALK', 'RUN', 'TURN', 'JUMP', 'SIT', 'BOW'} and not figure.upright:
            last, up, _warned, _c = _upright(figure)
            said.append("it stands up first, to frame {:d}".format(last))
            figure = Figure(rig, last)
        if kind in {'WALK', 'RUN'} and not points:
            # Nobody said where to: straight on, for as long as was asked for.
            pace = (1.75 if kind == 'RUN' else 0.74) * figure.height
            goal = figure.hips + _ahead(figure.heading) * pace * (args.get("seconds") or 3)
            points = [goal]
        if kind == 'TURN':
            if facing is None:
                raise ToolError("give at, the place [x, y, z] it turns to")
            points = []
        if kind in {'WALK', 'RUN', 'TURN'}:
            figure.careful = ('WALK', 'RUN')
            last, words, warned, contacts = _go(figure, kind, points, facing, args.get("seconds"))
        elif kind == 'SIT':
            last, words, warned, contacts = _sit(figure, args)
        elif kind == 'STAND':
            last, words, warned, contacts = _upright(figure, args.get("seconds"))
        elif kind == 'JUMP':
            last, words, warned, contacts = _jump(figure, args)
        elif kind in WHOLE:
            last, words, warned, contacts = _down(figure, kind, args)
        else:
            last, words, warned, contacts = _part(figure, kind, args)
        said += warned
    faults = check(rig, (first, last), contacts)
    acts = [row for row in json.loads(rig.get("aratasi_acts", "[]")) if row[0] != first or args.get("poses") or row[2] != args.get("motion")]
    rig["aratasi_acts"] = json.dumps((acts + [[int(first), int(last), args.get("motion", "poses")]])[-100:])  # For the timeline.
    others = any(o != rig and o.animation_data and o.animation_data.action for o in scene.objects)
    scene.frame_start = min(scene.frame_start, first) if others or before is not None else first
    scene.frame_end = max(last, scene.frame_end if others else last, before or 0)
    scene.frame_set(scene.frame_start)
    from .. import motion
    figure = skeleton.body(rig)
    behind = [obj.name for obj in motion.left_behind(figure)] if fresh else []
    if behind:
        said.append("NOTE: {:s} touch it and stay behind. If it wears or holds them, call act again with together: {!s}".format(
            ", ".join(map(one_line, behind[:20])), behind[:20]).replace("'", '"'))
    if faults:
        said.append("WARNING: " + "; ".join(faults) + ".")
    return "{:s} {:s}, from frame {:d} to {:d}.{:s}{:s}".format(
        name, words, first, last, " Its feet stand still while they carry it." if contacts and not faults else "",
        "".join("\n" + line for line in said if line))
