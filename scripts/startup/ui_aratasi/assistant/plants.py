# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Trees, bushes, grass, flowers, cactuses and rocks, each grown by its own rules, and as many of them as a wood needs.

One is a real shape. Many are a few different ones shown over and over, turned and sized by chance,
standing where plants stand: not on a road, not in water, not on a cliff, and not in a house.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import copies, lighting, motion, stages, weave
from . import land
from .base import ToolError, find_mesh, one_line, rounded, vector

KINDS = {  # Usual height, how many differ, and how far apart they stand for their height.
    'OAK': (9.0, 3, 0.8), 'BIRCH': (11.0, 3, 0.4), 'PINE': (14.0, 3, 0.33), 'PALM': (7.0, 3, 0.7), 'BUSH': (1.4, 3, 1.1), 'GRASS': (0.28, 3, 0.35),
    'FLOWERS': (0.35, 3, 0.8), 'CACTUS': (3.5, 3, 2.0), 'ROCK': (0.9, 4, 2.5)}
SEASONS = ('SPRING', 'SUMMER', 'AUTUMN', 'WINTER')
_TREES = land.TREES


class _Parts:
    """Shapes of several materials that become one mesh."""

    def __init__(self):
        self.points, self.faces, self.of, self.tints, self.count = [], [], [], [], 0

    def add(self, points, faces, material, tint=None):
        points, faces = np.asarray(points, np.float64).reshape(-1, 3), np.asarray(faces, np.int64)
        self.points.append(points)
        self.faces.append(faces + self.count)
        self.of.append(np.full(len(faces), material, np.int32))
        self.tints.append(np.full(len(points), 0.5) if tint is None else tint)
        self.count += len(points)

    def more(self, faces, material):
        """Further faces between the points that were added last."""
        faces = np.asarray(faces, np.int64)
        self.faces.append(faces + self.count - len(self.points[-1]))
        self.of.append(np.full(len(faces), material, np.int32))

    def tube(self, line, radii, sides, material):
        """A round branch along a line, closed at its end."""
        line, radii = np.asarray(line, float), np.asarray(radii, float)
        way = np.gradient(line, axis=0)
        way /= np.maximum(np.linalg.norm(way, axis=1), 1e-12)[:, None]
        one = np.cross(way[0], (0.0, 1.0, 0.0) if abs(way[0][1]) < 0.9 else (1.0, 0.0, 0.0))
        rings = []
        turn = np.arange(sides) / sides * math.tau
        for i in range(len(line)):
            one = one - way[i] * one.dot(way[i])
            one /= max(np.linalg.norm(one), 1e-12)
            two = np.cross(way[i], one)
            rings.append(line[i] + radii[i] * (np.cos(turn)[:, None] * one + np.sin(turn)[:, None] * two))
        a = np.arange(sides)
        b = (a + 1) % sides
        faces = np.concatenate([np.stack([a + sides * i, b + sides * i, b + sides * (i + 1), a + sides * (i + 1)], axis=1) for i in range(len(line) - 1)])
        self.add(np.concatenate(rings), faces, material)

    def mesh(self, name, materials):
        mesh = bpy.data.meshes.new(name)
        points = np.concatenate(self.points).astype(np.float32)
        mesh.vertices.add(len(points))
        mesh.vertices.foreach_set("co", points.ravel())
        sizes = np.concatenate([np.full(len(f), f.shape[1], np.int32) for f in self.faces])
        loops = np.concatenate([f.ravel() for f in self.faces]).astype(np.int32)
        mesh.loops.add(len(loops))
        mesh.loops.foreach_set("vertex_index", loops)
        mesh.polygons.add(len(sizes))
        mesh.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int32))
        mesh.polygons.foreach_set("material_index", np.concatenate(self.of))
        mesh.update(calc_edges=True)
        mesh.shade_smooth()
        mesh.attributes.new("tint", 'FLOAT', 'POINT').data.foreach_set("value", np.concatenate(self.tints).astype(np.float32))
        for made in materials:
            mesh.materials.append(made)
        return mesh


def _unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


def _leaves(parts, places, ways, length, wide, chance, material, droop=0.3, hang=0.0):
    """Small folded leaves, each its own way."""
    count = len(places)
    if not count:
        return
    away = ways + chance.normal(0, 0.65, (count, 3)) + (0, 0, droop * -0.5)
    away[:, 2] -= hang
    away /= np.linalg.norm(away, axis=1)[:, None]
    up = np.array([0, 0, 1.0]) + chance.normal(0, 0.45, (count, 3))
    side = np.cross(away, up)
    side /= np.maximum(np.linalg.norm(side, axis=1), 1e-9)[:, None]
    over = np.cross(side, away)
    size = (length * chance.uniform(0.7, 1.2, count))[:, None]
    half = side * size * wide / 2
    fold = over * size * 0.12
    points = np.stack([places, places + away * size * 0.45 + half + fold, places + away * size - fold * 0.8, places + away * size * 0.45 - half + fold], axis=1)
    index = np.arange(count)[:, None] * 4
    faces = np.concatenate([index + (0, 1, 2), index + (0, 2, 3)])
    parts.add(points.reshape(-1, 3), faces, material, np.repeat(chance.random(count), 4))


def _branch(start, way, length, count, chance, bent, rise):
    """A line that wanders a little and turns up (or down) as it grows."""
    points, step = [np.asarray(start, float)], length / count
    way = _unit(np.asarray(way, float))
    for _ in range(count):
        way = _unit(way + chance.normal(0, bent, 3) + np.array([0, 0, rise]))
        points.append(points[-1] + way * step)
    return np.array(points)


def _on(line, t):
    """The place and the direction at the share ``t`` of a line."""
    x = t * (len(line) - 1)
    i = min(int(x), len(line) - 2)
    return line[i] + (line[i + 1] - line[i]) * (x - i), _unit(line[i + 1] - line[i])


def _aside(way, angle, turn):
    one = _unit(np.cross(way, (0.0, 0.0, 1.0) if abs(way[2]) < 0.95 else (1.0, 0.0, 0.0)))
    two = np.cross(way, one)
    return way * math.cos(angle) + (one * math.cos(turn) + two * math.sin(turn)) * math.sin(angle)


def _broadleaf(parts, height, chance, *, clear, thick, open_, hang, leaves, leaf, bare, stems=1, wide=0.62):
    """An oak, a birch or a bush: a stem that divides again and again, with leaves on the last twigs."""
    twigs = []

    def grow(line, radius, level):
        many = {0: 17 if stems == 1 else 6, 1: 8, 2: 5}[level]
        length = np.linalg.norm(np.diff(line, axis=0), axis=1).sum()
        begin = chance.uniform(0, math.tau)
        for i in range(many):
            t = (clear if level == 0 else 0.25) + (0.98 - (clear if level == 0 else 0.25)) * ((i + chance.uniform(0.1, 0.9)) / many)
            at, way = _on(line, t)
            angle = open_ * chance.uniform(0.75, 1.2) * (1.15 - 0.55 * t if level == 0 else 1)
            out = _aside(way, angle, begin + 2.4 * i + chance.normal(0, 0.25))
            share = (math.sin(math.pi * min(0.25 + 0.75 * (t - clear) / (1 - clear), 1) ** 0.8) * 0.5 + 0.22) if level == 0 else 0.62 * (1.1 - 0.5 * t)
            long_ = (wide * height * share if level == 0 else length * share) * chance.uniform(0.8, 1.15)
            count = (6, 5, 4)[level]
            child = _branch(at, out, long_, count, chance, 0.13, (0.07 if level == 0 else 0.02) - hang * (level + 1) * 0.5)
            thin = radius * (1 - 0.8 * t) * (0.5 if level == 0 else 0.55)
            parts.tube(child, np.linspace(max(thin, 0.0012 * height), max(thin * 0.25, 0.0006 * height), len(child)), (6, 4, 3)[level], 0)
            if level < 2:
                grow(child, thin, level + 1)
            else:
                twigs.append(child)
    for stem in range(stems):
        lean = np.array([0, 0, 1.0]) if stems == 1 else _unit(np.array([math.cos(stem * 2.4), math.sin(stem * 2.4), chance.uniform(0.9, 1.8)]))
        start = np.array([0, 0, -0.02 * height]) if stems == 1 else np.array([*(lean[:2] * 0.05 * height), -0.02 * height])
        trunk = _branch(start, lean, height * (0.93 if stems == 1 else 0.7), 10, chance, 0.05 if stems == 1 else 0.12, 0.05)
        radius = thick * height * np.linspace(1, 0.12, len(trunk)) ** 0.9
        radius[0] *= 1.45  # The foot spreads.
        parts.tube(trunk, radius, 10, 0)
        grow(trunk, thick * height, 0)
    if bare:
        return
    ends = np.concatenate([twig[1:] for twig in twigs])
    ways = np.concatenate([np.diff(twig, axis=0) for twig in twigs])
    ways /= np.linalg.norm(ways, axis=1)[:, None]
    which = chance.integers(0, len(ends), leaves)
    shift = chance.random(leaves)[:, None]
    _leaves(parts, ends[which] - ways[which] * shift * (height * 0.03), ways[which], leaf, 0.62, chance, 1, hang=hang * 3)


def _pine(parts, height, chance, dense):
    trunk = _branch((0, 0, -0.02 * height), (0, 0, 1), 1.02 * height, 14, chance, 0.012, 0.05)
    radius = 0.017 * height * np.linspace(1, 0.05, len(trunk))
    radius[0] *= 1.4
    parts.tube(trunk, radius, 9, 0)
    whorls = 40
    places, ways, lengths = [], [], []
    for i in range(whorls):
        t = 0.12 + 0.87 * ((i + (chance.uniform(-0.35, 0.35) if 0 < i < whorls - 1 else 0)) / (whorls - 1)) ** 0.92
        at, _way = _on(trunk, t)
        long_ = 0.25 * height * (1 - t) ** 0.8 * (0.75 if i < 2 else 1) + 0.012 * height
        many = 6 if t < 0.8 else 5
        begin = chance.uniform(0, math.tau)
        for k in range(many):
            turn = begin + math.tau * k / many + chance.normal(0, 0.14)
            tilt = -0.05 - 0.45 * (1 - t) + 1.6 * max(t - 0.7, 0) + chance.normal(0, 0.08)
            out = np.array([math.cos(turn), math.sin(turn), tilt])
            line = _branch(at, out, long_ * chance.uniform(0.7, 1.18), 5, chance, 0.06, 0.05)
            parts.tube(line, np.linspace(0.0042 * height * (1 - t) + 0.0012 * height, 0.0006 * height, len(line)), 4, 0)
            side = _unit(np.cross(out, (0, 0, 1)))
            twigs = max(int(9 * (1 - t) + 3), 4)
            for j in range(twigs * 2 + 1):
                s = 0.16 + 0.84 * (j // 2 + 1) / (twigs + 1) if j < twigs * 2 else 0.8
                spot, way = _on(line, min(s, 0.999))
                aside = _unit(way * 0.85 + side * (1 if j % 2 else -1) * (0 if j == twigs * 2 else 0.95) + np.array([0, 0, chance.normal(-0.12, 0.1)]))
                size = long_ * (0.36 * (1.15 - s) + 0.09) + 0.008 * height
                places.append(spot)
                ways.append(aside)
                lengths.append(size)
    places, ways, lengths = np.array(places), np.array(ways), np.array(lengths)
    # Needles all around every twig, as thin triangles.
    per = 30 if dense else 9
    count = len(places) * per
    base, way, long_ = np.repeat(places, per, axis=0), np.repeat(ways, per, axis=0), np.repeat(lengths, per)
    along = chance.random(count)
    turn = chance.uniform(0, math.tau, count)
    one = np.cross(way, (0, 0, 1.0))
    one /= np.maximum(np.linalg.norm(one, axis=1), 1e-9)[:, None]
    two = np.cross(way, one)
    out = way * 0.75 + one * np.cos(turn)[:, None] * 0.7 + two * np.sin(turn)[:, None] * 0.4
    out /= np.linalg.norm(out, axis=1)[:, None]
    begin = base + way * (along * long_)[:, None]
    needle = height * (0.012 if dense else 0.022)
    half = np.cross(out, chance.normal(0, 1, (count, 3)))
    half *= (needle * (0.1 if dense else 0.16)) / np.maximum(np.linalg.norm(half, axis=1), 1e-9)[:, None]
    points = np.stack([begin - half, begin + half, begin + out * needle * chance.uniform(0.7, 1.2, count)[:, None]], axis=1).reshape(-1, 3)
    parts.add(points, np.arange(count * 3).reshape(-1, 3), 1, np.repeat(chance.random(count), 3))


def _palm(parts, height, chance):
    lean = chance.uniform(0, math.tau)
    t = np.linspace(0, 1, 26)
    bow = 0.16 * height * t ** 1.8
    trunk = np.stack([np.cos(lean) * bow, np.sin(lean) * bow, t * height * 0.8 - 0.02 * height], axis=1)
    radius = height * (0.021 - 0.007 * t) * (1 + 0.1 * (np.arange(26) % 2))
    radius[:2] *= 1.35
    parts.tube(trunk, radius, 12, 0)
    top = trunk[-1]
    for i in range(19):
        turn = 2.4 * i + chance.normal(0, 0.1)
        rise = 1.25 - 1.75 * i / 18
        long_ = height * chance.uniform(0.36, 0.43)
        line, way = [top], _unit(np.array([math.cos(turn), math.sin(turn), rise]))
        for _ in range(12):
            way = _unit(way + np.array([0, 0, -0.13]))
            line.append(line[-1] + way * long_ / 12)
        line = np.array(line)
        parts.tube(line, np.linspace(0.0045, 0.0008, len(line)) * height, 4, 1)
        side = _unit(np.cross(way, (0, 0, 1)))
        points, tints = [], []
        for k in range(54):
            s = 0.12 + 0.87 * (k // 2) / 27
            at, along = _on(line, s)
            size = long_ * 0.27 * math.sin(math.pi * min(s * 0.85 + 0.16, 1)) + 0.01 * height
            out = _unit(side * (1 if k % 2 else -1) + along * 0.75 + np.array([0, 0, -0.12 + chance.normal(0, 0.07)]))
            half = _unit(np.cross(out, np.cross(along, out))) * size * 0.045
            half = _unit(along - out * along.dot(out)) * size * 0.05 if np.linalg.norm(half) < 1e-9 else half
            middle = at + out * size * 0.5
            tip = at + out * size * 0.95 + np.array([0, 0, -0.28 * size])
            points += [at, middle + half, tip, middle - half]
            tints += [chance.random()] * 4
        index = np.arange(54)[:, None] * 4
        parts.add(points, np.concatenate([index + (0, 1, 2), index + (0, 2, 3)]), 1, np.array(tints))


def _blades(parts, height, chance, count, spread, material, wide=0.022):
    """Bent blades of grass from one spot."""
    turn, away = chance.uniform(0, math.tau, count), np.sqrt(chance.random(count)) * spread
    foot = np.stack([np.cos(turn) * away, np.sin(turn) * away, np.full(count, -0.02 * height)], axis=1)
    out = np.stack([np.cos(turn + chance.normal(0, 0.7, count)), np.sin(turn + chance.normal(0, 0.7, count)), np.zeros(count)], axis=1)
    tall, bend = height * chance.uniform(0.55, 1.0, count), chance.uniform(0.1, 0.75, count)
    side = np.stack([-out[:, 1], out[:, 0], np.zeros(count)], axis=1) * (height * wide)
    rows = []
    for t in (0, 0.4, 0.75):
        middle = foot + out * (bend * tall * t * t)[:, None] + np.array([0, 0, 1.0]) * (tall * (t - 0.28 * bend * t * t))[:, None]
        rows += [middle - side * (1 - t * 0.75), middle + side * (1 - t * 0.75)]
    rows.append(foot + out * (bend * tall)[:, None] + np.array([0, 0, 1.0]) * (tall * (1 - 0.28 * bend))[:, None])
    points = np.stack(rows, axis=1).reshape(-1, 3)
    index = np.arange(count)[:, None] * 7
    tint = np.repeat(chance.random(count), 7)
    parts.add(points, np.concatenate([index + (0, 1, 3, 2), index + (2, 3, 5, 4)]), material, tint)
    parts.more(index + (4, 5, 6), material)


def _flowers(parts, height, chance):
    _blades(parts, height * 0.6, chance, 26, height * 0.28, 0, 0.03)
    for i in range(6):
        turn, away = 2.4 * i, height * 0.3 * math.sqrt((i + 0.4) / 6)
        line = _branch((math.cos(turn) * away, math.sin(turn) * away, -0.02 * height), (0, 0, 1), height * chance.uniform(0.7, 1.0), 5, chance, 0.07, 0.1)
        parts.tube(line, np.full(len(line), 0.009 * height), 5, 0)
        top, way = line[-1], _unit(line[-1] - line[-2] + chance.normal(0, 0.12 * height, 3) * 0.3)
        size = height * 0.15
        petals = 9
        for ring, count in ((1.0, petals), (0.72, petals)):
            for k in range(count):
                out = _aside(way, 1.25 if ring == 1 else 0.95, math.tau * (k + (0 if ring == 1 else 0.5)) / count)
                side = _unit(np.cross(way, out)) * size * 0.24 * ring
                reach = size * ring
                points = [top, top + out * reach * 0.55 + side + way * reach * 0.08, top + out * reach - way * reach * 0.02, top + out * reach * 0.55 - side + way * reach * 0.08]
                parts.add(points, [[0, 1, 2], [0, 2, 3]], 1, np.full(4, chance.random()))
        bud = np.array([top + way * size * (0.13 * math.cos(a) + 0.02) for a in np.linspace(math.pi / 2, 0, 4)])
        parts.tube(bud, size * 0.26 * np.sin(np.linspace(math.pi / 2, 0.12, 4)), 9, 2)


def _cactus(parts, height, chance):
    def arm(line, radius):
        """A ribbed column with a round end."""
        line = np.asarray(line, float)
        far = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        spots = np.linspace(0, far[-1], 40)
        line = np.stack([np.interp(spots, far, line[:, i]) for i in range(3)], axis=1)
        rest = far[-1] - spots
        radii = radius * np.sqrt(np.clip(1 - np.clip(1 - rest / (radius * 1.3), 0, 1) ** 2, 0.004, 1))
        before = parts.count
        parts.tube(line, radii, 36, 0)
        points = parts.points[-1].reshape(40, 36, 3)
        rib = np.where(np.arange(36) % 3 == 0, 1.12, 0.94)[None, :, None]
        parts.points[-1] = (line[:, None] + (points - line[:, None]) * rib).reshape(-1, 3)
        parts.tints[-1] = np.tile(np.where(np.arange(36) % 3 == 0, 0.9, 0.2), 40)
        return before
    thick = 0.065 * height
    arm(_branch((0, 0, -0.03 * height), (0, 0, 1), height * 1.03, 8, chance, 0.012, 0.05), thick)
    for i in range(int(chance.integers(1, 4))):
        turn = 2.4 * i + chance.uniform(0, 1)
        z, out = height * chance.uniform(0.35, 0.58), np.array([math.cos(turn), math.sin(turn), 0])
        reach, rise = thick * chance.uniform(3.0, 3.8), height * chance.uniform(0.2, 0.38)
        bend = [np.array([0, 0, z]) + out * reach * math.sin(a) + np.array([0, 0, reach * 0.55 * (1 - math.cos(a))]) for a in np.linspace(0, math.pi / 2, 9)]
        arm([*bend, bend[-1] + np.array([0, 0, rise])], thick * 0.68)


def _rock(parts, height, chance, fine):
    import bmesh
    form = bmesh.new()
    bmesh.ops.create_icosphere(form, subdivisions=5 if fine else 4, radius=1.0)
    points = np.array([v.co[:] for v in form.verts])
    faces = np.array([[v.index for v in f.verts] for f in form.faces])
    form.free()
    for _ in range(14):  # Broken off along flat faces, as stone breaks.
        way = _unit(chance.normal(0, 1, 3))
        reach = chance.uniform(0.62, 0.92)
        over = points @ way - reach
        points -= np.where(over > 0, over * 0.93, 0)[:, None] * way
    seed = int(chance.integers(1, 1 << 30))
    far = _unit_rows(points)
    rough = sum(land._noise(far[:, i] * 2.2 * 2 ** k + 3 * i, far[:, (i + 1) % 3] * 2.2 * 2 ** k - k, seed + 7 * k + i) * 0.5 ** k for i in range(3) for k in range(5)) / 3
    points = points * (1 + 0.13 * rough)[:, None]
    points *= np.array([chance.uniform(0.9, 1.35), chance.uniform(0.75, 1.1), chance.uniform(0.6, 0.85)])
    low, high = points[:, 2].min(), points[:, 2].max()
    points[:, 2] -= low + 0.22 * (high - low)  # It lies in the ground, not on it.
    points *= height / points[:, 2].max()
    parts.add(points, faces, 0, np.clip(0.5 + rough, 0, 1))


def _unit_rows(points):
    return points / np.maximum(np.linalg.norm(points, axis=1), 1e-9)[:, None]


# -----------------------------------------------------------------------------
# What they look like

_LEAVES = {'SPRING': ((0.16, 0.34, 0.04), (0.3, 0.5, 0.08)), 'SUMMER': ((0.07, 0.18, 0.025), (0.19, 0.33, 0.055)),
           'AUTUMN': ((0.55, 0.13, 0.015), (0.75, 0.42, 0.04)), 'WINTER': ((0.06, 0.09, 0.04), (0.12, 0.14, 0.07))}


def _bark(name, dark, light, height, birch=False):
    made, w, shader = weave.material(name, light)
    where = w.node('ShaderNodeTexCoord').outputs["Object"]
    size = 1 / max(height, 1e-6)
    if birch:
        lines = w.noise(w.vector('MULTIPLY', where, (3 * size * 9, 3 * size * 9, 40 * size * 9)), 1.0, 3.0)
        color = w.mix(w.ramp(lines, 0.6, 0.68), light, dark)
        relief = lines
    else:
        relief = w.noise(w.vector('MULTIPLY', where, (70 * size * 9, 70 * size * 9, 9 * size * 9)), 0.35, 6.0, 0.65)
        color = w.mix(w.ramp(relief, 0.35, 0.65), dark, light)
    w.tree.links.new(color, shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.9
    w.tree.links.new(w.out('ShaderNodeBump', (("Strength", 0.7), ("Distance", 0.004 * height), ("Height", relief))), shader.inputs["Normal"])
    return made


def _leaf(name, one, other, through=0.42, rough=0.5):
    """A leaf: every one a little different, every plant too, and light shines through."""
    made, w, shader = weave.material(name, tuple((a + b) / 2 for a, b in zip(one, other)))
    tint = w.node('ShaderNodeAttribute', attribute_name="tint").outputs["Fac"]
    plant = w.node('ShaderNodeObjectInfo').outputs["Random"]
    color = w.mix(w.math('ADD', w.math('MULTIPLY', tint, 0.65), w.math('MULTIPLY', plant, 0.35)), one, other)
    w.tree.links.new(color, shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Specular IOR Level"].default_value = 0.3
    if through:
        glow = w.node('ShaderNodeBsdfTranslucent', (("Color", color),))
        both = w.node('ShaderNodeMixShader', ((0, through),))
        end = next(n for n in made.node_tree.nodes if n.type == 'OUTPUT_MATERIAL')
        w.tree.links.new(shader.outputs[0], both.inputs[1])
        w.tree.links.new(glow.outputs[0], both.inputs[2])
        w.tree.links.new(both.outputs[0], end.inputs["Surface"])
    return made


def _looks(kind, season, height, color):
    leaves = _LEAVES[season]
    if color is not None and kind not in {'FLOWERS', 'ROCK'}:
        leaves = tuple(c * 0.75 for c in color[:3]), tuple(min(c * 1.2, 1) for c in color[:3])
    if kind == 'ROCK':
        made, w, shader = weave.material("Stone", (0.25, 0.235, 0.215) if color is None else color)
        where = w.node('ShaderNodeTexCoord').outputs["Object"]
        grain = w.noise(where, 5 / height, 8.0, 0.65)
        one, other = ((0.12, 0.11, 0.1), (0.3, 0.28, 0.255)) if color is None else (tuple(c * 0.6 for c in color[:3]), tuple(color[:3]))
        stone = w.mix(w.ramp(grain, 0.35, 0.65), one, other)
        if season != 'WINTER' and color is None:
            up = w.node('ShaderNodeSeparateXYZ', ((0, w.node('ShaderNodeNewGeometry').outputs["Normal"]),)).outputs[2]
            moss = w.math('MULTIPLY', w.ramp(up, 0.55, 0.95), w.ramp(w.noise(where, 2.2 / height, 5.0), 0.5, 0.64))
            stone = w.mix(moss, stone, (0.05, 0.085, 0.015))
        w.tree.links.new(stone, shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.9
        w.tree.links.new(w.out('ShaderNodeBump', (("Strength", 0.6), ("Distance", 0.02 * height), ("Height", w.noise(where, 14 / height, 8.0, 0.7)))), shader.inputs["Normal"])
        return [made]
    if kind == 'CACTUS':
        return [_leaf("Cactus skin", (0.03, 0.075, 0.025), (0.17, 0.24, 0.1) if color is None else tuple(color[:3]), 0)]
    if kind == 'GRASS':
        return [_leaf("Grass blades", *(leaves if season != 'AUTUMN' or color is not None else ((0.3, 0.2, 0.05), (0.5, 0.38, 0.13))))]
    if kind == 'FLOWERS':
        petals = ((0.85, 0.12, 0.2), (0.95, 0.5, 0.55)) if color is None else (tuple(c * 0.8 for c in color[:3]), tuple(min(c * 1.15, 1) for c in color[:3]))
        return [_leaf("Stems", *_LEAVES['SUMMER']), _leaf("Petals", *petals), _leaf("Flower hearts", (0.55, 0.32, 0.02), (0.8, 0.5, 0.05), 0)]
    bark = {'BIRCH': ((0.035, 0.03, 0.028), (0.72, 0.69, 0.63)), 'PALM': ((0.13, 0.095, 0.06), (0.3, 0.24, 0.17)), 'PINE': ((0.07, 0.04, 0.025), (0.2, 0.12, 0.075))}.get(
        kind, ((0.045, 0.032, 0.022), (0.16, 0.12, 0.085)))
    if kind == 'PINE':
        leaves = ((0.03, 0.095, 0.03), (0.085, 0.19, 0.055)) if color is None else leaves
    elif kind == 'PALM':
        leaves = ((0.07, 0.18, 0.025), (0.2, 0.33, 0.06)) if color is None else leaves
    return [_bark("{:s} bark".format(kind.title()), *bark, height, kind == 'BIRCH'), _leaf("{:s} leaves".format(kind.title()), *leaves)]


def _one(kind, name, height, seed, season, looks, dense):
    chance = np.random.default_rng(seed)
    parts = _Parts()
    bare = season == 'WINTER'
    if kind == 'OAK':
        _broadleaf(parts, height, chance, clear=0.26, thick=0.034, open_=1.0, hang=0.0, leaves=34000 if dense else 9000, leaf=height * (0.021 if dense else 0.037), bare=bare)
    elif kind == 'BIRCH':
        _broadleaf(parts, height, chance, clear=0.3, thick=0.013, open_=0.75, hang=0.055, leaves=30000 if dense else 8000, leaf=height * (0.0135 if dense else 0.024), bare=bare, wide=0.36)
    elif kind == 'BUSH':
        _broadleaf(parts, height, chance, clear=0.12, thick=0.014, open_=0.8, hang=0.0, leaves=9000 if dense else 3000, leaf=height * (0.042 if dense else 0.068), bare=bare, stems=6, wide=0.5)
    elif kind == 'PINE':
        _pine(parts, height, chance, dense)
    elif kind == 'PALM':
        _palm(parts, height, chance)
    elif kind == 'GRASS':
        _blades(parts, height, chance, 60 if dense else 34, height * 0.42, 0)
    elif kind == 'FLOWERS':
        _flowers(parts, height, chance)
    elif kind == 'CACTUS':
        _cactus(parts, height, chance)
    else:
        _rock(parts, height, chance, dense)
    if kind not in {'ROCK'}:  # Exactly as tall as was asked for.
        top = max(p[:, 2].max() for p in parts.points)
        parts.points = [p * (height / top) for p in parts.points]
    obj = bpy.data.objects.new(name, parts.mesh(name, looks))
    bpy.context.scene.collection.objects.link(obj)
    return obj


# -----------------------------------------------------------------------------
# Where they stand

def _places(kind, ground, count, apart, at, radius, chance, away):
    """Places on the ground for a kind of plant, and how steep it is there."""
    shown = ground.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = shown.to_mesh()
    try:
        mesh.calc_loop_triangles()
        corners = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
        points = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", points)
        may = np.ones(len(mesh.vertices), np.float32)
        if "grow" in mesh.attributes and kind != 'ROCK':
            mesh.attributes["grow"].data.foreach_get("value", may)
        elif "path" in mesh.attributes:
            mesh.attributes["path"].data.foreach_get("value", may)
            may = 1 - may
    finally:
        shown.to_mesh_clear()
    matrix = np.array(ground.matrix_world, np.float64)
    corners = corners.reshape(-1, 3)
    points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    a, b, c = (points[corners[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    area = np.linalg.norm(normal, axis=1)
    facing = normal[:, 2] / np.maximum(area, 1e-30)
    weight = area * may[corners].min(axis=1) ** 2 * (facing > (0.45 if kind == 'ROCK' else 0.68))
    middle = (a + b + c) / 3
    if at is not None:
        long_ = np.sqrt(area.max())
        weight = weight * (np.hypot(middle[:, 0] - at.x, middle[:, 1] - at.y) < radius + long_)
    if not weight.sum() > 0:
        raise ToolError("nothing can grow there: it is too steep, a path, under water, or beside {:s}".format(one_line(ground.name)))
    whole = float(weight.sum())
    kept, cells = [], {}
    tries = min(count * 14, 1_200_000)
    which = chance.choice(len(area), tries, p=weight / whole)
    u, v = chance.random(tries), chance.random(tries)
    over = u + v > 1
    u[over], v[over] = 1 - u[over], 1 - v[over]
    found = a[which] + (b - a)[which] * u[:, None] + (c - a)[which] * v[:, None]
    good = np.ones(tries, bool)
    if at is not None:
        good &= np.hypot(found[:, 0] - at.x, found[:, 1] - at.y) <= radius
    for low, high in away:
        good &= ~((found[:, 0] > low[0]) & (found[:, 0] < high[0]) & (found[:, 1] > low[1]) & (found[:, 1] < high[1]) & (found[:, 2] < high[2]))
    if kind in _TREES | {'BUSH', 'FLOWERS'}:  # In groups, with clearings between them.
        wide = max(apart * 9, 1e-6)
        good &= land._noise(found[:, 0] / wide, found[:, 1] / wide, 77) + 0.35 > chance.random(tries) * 0.8
    found, which = found[good], which[good]
    if apart > 0:
        for index, (x, y) in enumerate(found[:, :2].tolist()):
            cell = int(x // apart), int(y // apart)
            if all((x - o[0]) ** 2 + (y - o[1]) ** 2 >= apart * apart for i in (-1, 0, 1) for j in (-1, 0, 1) for o in cells.get((cell[0] + i, cell[1] + j), ())):
                cells.setdefault(cell, []).append((x, y))
                kept.append(index)
                if len(kept) == count:
                    break
    else:
        kept = list(range(min(count, len(found))))
    return found[kept], normal[which[kept]] / np.maximum(area[which[kept]], 1e-30)[:, None], whole


def grow(args):
    """The tool ``grow``."""
    kind = args["kind"]
    usual, differ, wide = KINDS[kind]
    height = float(args.get("height", usual))
    if not 0.005 <= height <= 150:
        raise ToolError("height is in metres, from 0.005 to 150")
    season = args.get("season", 'SUMMER')
    seed = int(args.get("seed", 1))
    name = args.get("name") or {'FLOWERS': "Flowers", 'GRASS': "Grass"}.get(kind, kind.title())
    color = None
    if args.get("color"):
        from .. import materials
        color = materials.hex_color(args["color"])
    count = int(args.get("count", 0))
    if count > 200_000:
        raise ToolError("200000 are the most at once")
    stages.set_mode('OBJECT')
    many = "on" in args or "radius" in args or count > 1
    ground = None
    if args.get("on"):
        ground = find_mesh(args["on"])
    elif many:
        ground = land.of(bpy.context.scene)
        if ground is None:
            raise ToolError("say with on which mesh they stand on, or make land first with landscape")
    looks = _looks(kind, season, height, color)
    if not many:
        obj = _one(kind, name, height, seed, season, looks, True)
        place = vector(args.get("location", (0, 0, 0)), "location")
        here = land.of(bpy.context.scene)
        level = land.height_at(here, place.x, place.y) if here is not None and abs(place.z) < 1e-9 else None
        obj.location = place if level is None else (place.x, place.y, level)
        obj["aratasi_grown"] = kind  # The wind knows by this how far it gives way.
        bpy.context.view_layer.update()
        size = obj.dimensions
        return "grew {:s}, {:.3g} m high and {:.3g} m wide, with {:d} points, its foot at {!s}".format(
            one_line(obj.name), motion._bounds(obj)[1].z - obj.location.z, max(size.x, size.y), len(obj.data.vertices), rounded(obj.location))
    at = vector(args["location"], "location") if "location" in args else None
    low, high = motion._bounds(ground)
    radius = float(args.get("radius", 0)) or (max((high - low).xy) if kind in _TREES | {'ROCK', 'BUSH'} else min(max((high - low).xy), 60 * height))
    if at is None:
        at = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, 0))
    apart = float(args.get("apart", wide * height))
    if apart < 0:
        raise ToolError("apart cannot be less than 0")
    # Room for what stands there: half a crown, so that no branch goes through a wall.
    room = 0.3 * height if kind in _TREES else 0.1 * height
    away = []
    for obj in bpy.context.scene.objects:
        if obj == ground or obj.type not in {'MESH', 'CURVE'} or lighting.AROUND in obj or obj.get("aratasi_plant") or not obj.visible_get():
            continue
        a, b = land.footing(obj, 0.3 if kind in _TREES else 0.05)  # Under a crown there is room for grass, but not for another tree.
        if copies.TAG in obj or max((b - a).xy) > 0.6 * max((high - low).xy):
            continue
        if obj.get("aratasi_grown") in {'GRASS', 'FLOWERS'}:
            continue
        away.append(((a.x - room, a.y - room), (b.x + room, b.y + room, b.z + 1)))
    chance = np.random.default_rng(seed)
    if not count:
        share = {'GRASS': 14, 'FLOWERS': 0.6, 'ROCK': 0.004, 'BUSH': 0.02}.get(kind, 0.5 / max(apart * apart, 1e-6))
        area = min(math.pi * radius ** 2, (high - low).x * (high - low).y)
        count = int(np.clip(area * share, 5, 40_000 if kind in {'GRASS', 'FLOWERS'} else 3_000))
    places, facing, _whole = _places(kind, ground, count, apart if kind not in {'GRASS'} else 0.0, at, radius, chance, away)
    if not len(places):
        raise ToolError("no place was found for any of them; give a larger radius or a smaller apart")
    differ = min(differ, len(places))
    dense = len(places) <= 60
    which = chance.integers(0, differ, len(places))
    which[:differ] = np.arange(differ)
    made, total = [], 0
    for i in range(differ):
        mine = np.nonzero(which == i)[0]
        one = _one(kind, "{:s} {:d}".format(name, i + 1), height, seed * 101 + i, season, looks, dense)
        one["aratasi_plant"] = kind
        one.location = places[mine[0]]
        one.rotation_euler.z = float(chance.uniform(0, math.tau))
        made.append(one)
        total += 1
        bpy.context.view_layer.update()
        rest = mine[1:]
        if len(rest):
            turns = np.zeros((len(rest), 3))
            turns[:, 2] = chance.uniform(0, math.tau, len(rest))
            if kind in {'GRASS', 'ROCK', 'FLOWERS'}:  # These follow the slope; trees grow straight up.
                turns[:, 0], turns[:, 1] = _tilts(facing[rest], turns[:, 2])
            sizes = chance.uniform(0.72, 1.25, len(rest)) if kind != 'ROCK' else np.exp(chance.normal(-0.35, 0.55, len(rest)))
            # Every copy is turned from how the first one stands.
            group = copies.make("{:s} {:d} copies".format(name, i + 1), [one], places[rest], turns, sizes)
            group["aratasi_plant"] = kind
            made.append(group)
            total += len(rest)
    for obj in made:
        lighting.surround(bpy.context.scene, obj, "PLANTS")
    bpy.context.view_layer.update()
    text = "grew {:d} {:s} on {:s}, within {:.3g} m of [{:.4g}, {:.4g}], about {:.3g} m high, in {:d} different forms: {:s}.".format(
        total, kind.lower() if kind in {'GRASS', 'FLOWERS'} else kind.lower() + ("es" if kind in {'BIRCH', 'BUSH', 'CACTUS'} else "s"), one_line(ground.name), radius, at.x, at.y, height, differ,
        ", ".join(one_line(o.name) for o in made))
    if total < 0.7 * count and "count" in args:
        text += " NOTE: {:d} were asked for. More do not fit {:.3g} m apart on the ground that is free there; give a smaller apart or a larger radius.".format(count, apart)
    return text


def _tilts(facing, turn):
    """How something turned about its height by ``turn`` leans to stand on a slope: about X and Y, in this order."""
    # The slope, seen from the thing: for the order XYZ the turn about Z comes last.
    x = facing[:, 0] * np.cos(turn) + facing[:, 1] * np.sin(turn)
    y = -facing[:, 0] * np.sin(turn) + facing[:, 1] * np.cos(turn)
    return np.arctan2(-y, np.maximum(facing[:, 2], 1e-6)), np.arcsin(np.clip(x, -1, 1))
