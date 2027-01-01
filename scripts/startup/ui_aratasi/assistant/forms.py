# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Bodies out of forms that melt into each other: animals, creatures, and all else that is grown or moulded.

A sculptor begins with masses at the right places: a ribcage, a skull, a limb that is thick at the thigh and thin above the foot. Here each of them is
a path with a thickness at every point, or an egg, and their common surface is found by calculation, fine where the forms are small. What each form is
called, how long its hair is, what colour it has and which way its hair lies goes over to the skin, so that everything that comes later knows its place.

The forms are kept on the object. A form given again under the name of its part takes the place of the old one, and the skin is found anew.
"""

import concurrent.futures
import json
import math
import os

import bpy
import numpy as np
from mathutils import Euler, Vector

from . import animals, room
from .base import ToolError, figure, one_line

KEPT, MADE = "aratasi_forms", "aratasi_forms_made"
FLOW, FUR, COAT, SHINE = "aratasi_flow", "aratasi_fur", "aratasi_coat", "aratasi_shine"
_BLOCK = 16  # Cells of a block, along each side.
_MOST = 200  # Forms.


def _side_by_side(work, items):
    """Do the same work for many pieces that do not depend on each other, on several cores. Gives the results in their order."""
    if len(items) < 4:
        return [work(item) for item in items]
    with concurrent.futures.ThreadPoolExecutor(min(max((os.cpu_count() or 2) - 2, 1), 8)) as pool:
        return list(pool.map(work, items, chunksize=1))


def _flat(points):
    return np.sqrt(np.einsum("ij,ij->i", points, points))


class _Path:
    """A round bar that runs smoothly through points, with a radius at each. ``wide`` is its size across (X) against its size the other way."""

    def __init__(self, points, wide):
        points = np.array(points, dtype=np.float64)
        self.wide, self.curve = wide, None
        if len(points) == 1:
            points = np.concatenate([points, points + (0, 1e-6, 0, 0)])
        if len(points) > 2:  # Smooth through the points, with four pieces from one to the next.
            ends = np.concatenate([[2 * points[0] - points[1]], points, [2 * points[-1] - points[-2]]])
            t = np.linspace(0, 1, 5)[:-1, None]
            pieces = []
            for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
                piece = 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
                piece[:, 3] = np.clip(piece[:, 3], min(b[3], c[3]), max(b[3], c[3]))
                pieces.append(piece)
            self.curve = self._smooth_line(points)
            points = np.concatenate([*pieces, points[-1:]])
        self.nodes = points.astype(np.float32)
        across = np.array((max(wide, 1.0), 1.0, 1.0))
        self.low = (points[:, :3] - points[:, 3:] * across).min(axis=0)
        self.high = (points[:, :3] + points[:, 3:] * across).max(axis=0)
        self.thin = max(float(points[:, 3].min()), float(points[:, 3].max()) * 0.35) * min(wide, 1.0)
        self.thick = float(points[:, 3].mean()) * min(wide, 1.0)

    @staticmethod
    def _smooth_line(points):
        """The line through ``points`` itself: for each stretch the four numbers of a cubic, for x, y, z and the radius. The radius never swings beyond them."""
        ends = np.concatenate([[2 * points[0] - points[1]], points, [2 * points[-1] - points[-2]]])
        slope = (ends[2:] - ends[:-2]) / 2
        step = np.diff(points[:, 3])
        turns = np.concatenate([[False], step[:-1] * step[1:] <= 0, [False]])
        most = 3 * np.minimum(np.abs(np.concatenate([step[:1], step])), np.abs(np.concatenate([step, step[-1:]])))
        slope[:, 3] = np.where(turns, 0.0, np.clip(slope[:, 3], -most, most))
        a, b, m, n = points[:-1], points[1:], slope[:-1], slope[1:]
        return np.stack([a, m, 3 * (b - a) - 2 * m - n, 2 * (a - b) + m + n], axis=1).astype(np.float32)

    def _nearest(self, points, u, curve):
        """From a first guess ``u``, how far along (in stretches) the smooth line is nearest to each point. Returns the way there and the radius."""
        many = len(curve)
        for _ in range(2):
            i = np.minimum(u.astype(np.int32), many - 1)
            t, c = (u - i)[:, None], curve[i][:, :, :3]
            off = c[:, 0] + t * (c[:, 1] + t * (c[:, 2] + t * c[:, 3])) - points
            along = c[:, 1] + t * (2 * c[:, 2] + 3 * t * c[:, 3])
            bent = 2 * c[:, 2] + 6 * t * c[:, 3]
            speed = np.einsum("ij,ij->i", along, along)
            slope = np.maximum(speed + np.einsum("ij,ij->i", off, bent), 0.25 * speed)
            u = np.clip(u - np.clip(np.einsum("ij,ij->i", off, along) / np.maximum(slope, 1e-12), -0.25, 0.25), 0, many)
        i = np.minimum(u.astype(np.int32), many - 1)
        t, c = (u - i)[:, None], curve[i]
        there = c[:, 0] + t * (c[:, 1] + t * (c[:, 2] + t * c[:, 3]))
        return points - there[:, :3], there[:, 3]

    def distance(self, points, exactly=False):
        """How far outside each point is. ``exactly`` goes by the smooth line, otherwise by the straight pieces of it, which is quicker and nearly the same."""
        narrow = np.array((1 / self.wide, 1, 1), dtype=np.float32)
        curve = None if self.curve is None or not exactly else self.curve * np.append(narrow, np.float32(1))
        p, nodes = points * narrow, self.nodes[:, :3] * narrow
        start, line, ra, more = nodes[:-1], nodes[1:] - nodes[:-1], self.nodes[:-1, 3], self.nodes[1:, 3] - self.nodes[:-1, 3]
        best = np.empty(len(points), dtype=np.float32)
        long = np.maximum(np.einsum("ij,ij->i", line, line), 1e-12)
        for first in range(0, len(points), 4096):  # All pieces at once, in portions that stay in the processor's own memory.
            away = p[first:first + 4096, None] - start
            along = np.clip(np.einsum("ijk,jk->ij", away, line) / long, 0, 1)
            away -= along[:, :, None] * line
            far = np.sqrt(np.einsum("ijk,ijk->ij", away, away))
            d = far - (ra + more * along)
            if curve is not None:  # The pieces are straight, and where two meet there would be a ring. So the nearest one only tells where to look.
                near = d.argmin(axis=1)
                rows = np.arange(len(near))
                away, thick = self._nearest(p[first:first + 4096], ((near + along[rows, near]) / 4).astype(np.float32), curve)
                away, far = away[:, None], np.sqrt(np.einsum("ij,ij->i", away, away))[:, None]
                d = far - thick[:, None]
            if self.wide != 1:  # As it is outside of the narrowed space.
                away[:, :, 0] /= self.wide
                d = d * np.where(far > 1e-6, far / np.maximum(np.sqrt(np.einsum("ijk,ijk->ij", away, away)), 1e-9), min(self.wide, 1))
            best[first:first + 4096] = d.min(axis=1)
        return best

    def along(self, points):
        """Which way the path runs beside each point."""
        return self._beside(points)[0]

    def far_along(self, points):
        """How far along the path each point is, in metres."""
        return self._beside(points)[1]

    def _beside(self, points):
        nodes = self.nodes[:, :3]
        best, way = np.full(len(points), np.inf), np.zeros((len(points), 3), dtype=np.float32)
        far_along, gone = np.zeros(len(points), dtype=np.float32), 0.0
        for i, (a, b) in enumerate(zip(nodes, nodes[1:])):
            line = b - a
            share = np.clip((points - a) @ line / max(float(line @ line), 1e-12), 0, 1)
            far = _flat(points - a - share[:, None] * line)
            before, after = nodes[max(i - 1, 0)], nodes[min(i + 2, len(nodes) - 1)]
            here = (b - before) * (1 - share[:, None]) + (after - a) * share[:, None]
            near, long = far < best, float(np.linalg.norm(line))
            best[near], way[near], far_along[near] = far[near], here[near], gone + share[near] * long
            gone += long
        return way / np.maximum(_flat(way), 1e-9)[:, None], far_along


class _Egg:
    def __init__(self, at, size, turn):
        self.at, self.radii = np.array(at, dtype=np.float32), np.array(size, dtype=np.float32) / 2
        self.turn = np.array(Euler([math.radians(v) for v in turn]).to_matrix(), dtype=np.float32) if any(turn) else None
        reach = self.radii if self.turn is None else np.sqrt(((self.turn * self.radii) ** 2).sum(axis=1))
        self.low, self.high = self.at - reach, self.at + reach
        self.thin = self.thick = float(self.radii.min())

    def distance(self, points, exactly=False):
        p = points - self.at
        if self.turn is not None:
            p = p @ self.turn
        near = _flat(p / self.radii)
        slope = _flat(p / (self.radii * self.radii))
        return np.where(near < 1e-6, -self.radii.min(), near * (near - 1) / np.maximum(slope, 1e-9)).astype(np.float32)

    def along(self, points):
        return np.tile(np.array((0, 0.94, -0.34), dtype=np.float32), (len(points), 1))  # Backwards and a little down.

    def far_along(self, points):
        return points[:, 1]


class Form:
    __slots__ = ("shape", "part", "soft", "cut", "low", "high", "told", "way")

    def __init__(self, told, side=0):
        flip = np.array((-1.0 if side < 0 else 1.0, 1.0, 1.0))
        if "path" in told:
            self.shape = _Path([(*(np.array(p[:3]) * flip), p[3]) for p in told["path"]], told.get("wide", 1.0))
        else:
            turn = told.get("turn", (0, 0, 0))
            self.shape = _Egg(np.array(told["at"]) * flip, told["size"], (turn[0], turn[1] * flip[0], turn[2] * flip[0]))
        self.told, self.cut = told, bool(told.get("cut"))
        self.way = None
        if "hair_way" in told:
            way = np.array(told["hair_way"], dtype=np.float32) * flip.astype(np.float32)
            self.way = way / max(float(np.linalg.norm(way)), 1e-9)
        self.part = told["part"] + {0: "", 1: " left", -1: " right"}[side]
        self.soft = max(told.get("soft", self.shape.thick * 0.5), 1e-5)
        self.low, self.high = self.shape.low - self.soft, self.shape.high + self.soft


    def lie_on(self, distance):
        """Bring the path, or the egg, to the skin of the other forms: a furrow, a vein, a wrinkle."""
        shape = self.shape
        places = shape.nodes[:, :3].copy() if isinstance(shape, _Path) else shape.at[None].copy()
        was, step = places.copy(), 2e-4 * max(float((self.high - self.low).max()), 1e-6) + 1e-7
        for _ in range(12):
            d = distance(places)
            slope = np.stack([distance(places + np.eye(3, dtype=np.float32)[i] * step) - d for i in range(3)], axis=1) / step
            places = places - (d / np.maximum((slope * slope).sum(axis=1), 0.3))[:, None] * slope
        if isinstance(shape, _Path):
            shape.nodes[:, :3], shape.curve = places, None
        else:
            shape.at = places[0]
        far = (places - was)
        self.low, self.high = self.low + np.minimum(far.min(axis=0), 0), self.high + np.maximum(far.max(axis=0), 0)
        shape.low, shape.high = shape.low + np.minimum(far.min(axis=0), 0), shape.high + np.maximum(far.max(axis=0), 0)


MARKINGS = ("STRIPES", "SPOTS", "PATCHES")


class Body:
    def __init__(self, told, stands=False):
        self.forms, self.stands = [], stands
        self.apart = []  # Claws, teeth, horns: they stand in the skin and do not melt into it.
        for one in [*(t for t in told if not t.get("cut")), *(t for t in told if t.get("cut"))]:
            (self.apart if one.get("apart") else self.forms).extend([Form(one, 1), Form(one, -1)] if one.get("mirror") else [Form(one)])
        under = [f for f in self.forms if not f.told.get("on_skin")]
        for form in self.forms:
            if form.told.get("on_skin") and under:
                form.lie_on(lambda points: self._melted(points, under))
        self.lows, self.highs = np.array([f.low for f in self.forms]), np.array([f.high for f in self.forms])
        solid = [f for f in self.forms if not f.cut]
        self.low, self.high = np.min([f.shape.low for f in solid], axis=0), np.max([f.shape.high for f in solid], axis=0)

    def _near(self, low, high):
        """The forms that can matter between two corners, in their order."""
        return [self.forms[i] for i in np.flatnonzero((self.lows <= high).all(axis=1) & (self.highs >= low).all(axis=1))]

    def _melted(self, points, forms, exactly=False):
        found = None
        for form in forms:
            d, soft = form.shape.distance(points, exactly), form.soft
            if found is None:  # Not a large number to begin with: beside it, small ones lose their last digits.
                if form.cut:
                    continue
                found = d
            elif form.cut:
                mix = np.clip(0.5 - 0.5 * (found + d) / soft, 0, 1)
                found = found - (d + found) * mix + soft * mix * (1 - mix)
            else:
                mix = np.clip(0.5 + 0.5 * (found - d) / soft, 0, 1)
                found = found + (d - found) * mix - soft * mix * (1 - mix)
        if found is None:
            return np.full(len(points), 1e3, dtype=np.float32)
        return np.maximum(found, -points[:, 2]) if self.stands else found

    def _groups(self, points, size):
        """Points that lie near each other, so that only the forms there have to be asked."""
        cells = np.floor((points - points.min(axis=0)) / size).astype(np.int64)
        keys = (cells[:, 0] << 42) + (cells[:, 1] << 21) + cells[:, 2]
        order = np.argsort(keys, kind="stable")
        return np.split(order, np.flatnonzero(np.diff(keys[order])) + 1)

    def distance(self, points, margin, exactly=False):
        """How far outside the skin each point is. Right near the skin; far away only that it is far."""
        found = np.empty(len(points), dtype=np.float32)

        def one(group):
            here = points[group]
            found[group] = self._melted(here, self._near(here.min(axis=0) - margin, here.max(axis=0) + margin), exactly)
        _side_by_side(one, self._groups(points, max(float((self.high - self.low).max()) / 24, margin)))
        return found

    def skin(self, voxel):
        """The surface as ``(points, quads)``."""
        import openvdb
        edge = voxel * 3
        grid = openvdb.FloatGrid(edge)
        grid.gridClass = openvdb.GridClass.LEVEL_SET
        first, last = np.floor(self.low / voxel / _BLOCK).astype(int) - 1, np.ceil(self.high / voxel / _BLOCK).astype(int) + 1
        steps = np.arange(_BLOCK)
        inner = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), axis=-1).reshape(-1, 3)
        nearest = np.round(steps / 5).astype(int)
        coarse = inner[(inner % 5 == 0).all(axis=1)]  # The corners of the block and some between.

        def one(block):
            """The values in a block, whether it is all inside, or None where there is nothing."""
            corner = block * _BLOCK
            forms = self._near(corner * voxel - edge, (corner + _BLOCK) * voxel + edge)
            if all(form.cut for form in forms):
                return None
            some = self._melted(((corner + coarse) * voxel).astype(np.float32), forms)
            if some.min() > voxel * 7:
                return None
            if some.max() < -voxel * 7:
                return True
            # Exact values are needed only where the skin passes; elsewhere it is enough to know which side it is.
            rough = some.reshape(4, 4, 4)[np.ix_(nearest, nearest, nearest)].ravel()
            passes = np.abs(rough) < voxel * 7.5
            values = np.where(rough > 0, edge, -edge).astype(np.float32)
            values[passes] = np.clip(self._melted(((corner + inner[passes]) * voxel).astype(np.float32), forms), -edge, edge)
            return values.reshape(_BLOCK, _BLOCK, _BLOCK)
        blocks = np.stack(np.meshgrid(*(np.arange(a, b) for a, b in zip(first, last)), indexing="ij"), axis=-1).reshape(-1, 3)
        for block, values in zip(blocks, _side_by_side(one, blocks)):
            at = tuple(int(v) for v in block * _BLOCK)
            if values is True:
                grid.fill(at, tuple(v + _BLOCK - 1 for v in at), -edge, False)
            elif values is not None:
                grid.copyFromArray(values, ijk=at)
        points, quads = grid.convertToQuads(isovalue=0.0)
        return _without_crumbs(np.asarray(points, dtype=np.float32) * voxel, np.asarray(quads)[:, ::-1])

    def onto(self, points, voxel, times=1):
        """Move points onto the skin."""
        step = voxel * 0.1
        for _ in range(times):
            d = self.distance(points, voxel * 2)
            slope = np.stack([self.distance(points + np.eye(3, dtype=np.float32)[i] * step, voxel * 2) - d for i in range(3)], axis=1) / step
            steep = np.maximum((slope * slope).sum(axis=1), 0.2)
            d = self.distance(points, voxel * 2, True)
            points = points - np.clip(d / steep, -voxel, voxel)[:, None] * slope
        return points

    def fineness(self, points):
        """How thin the form is that each point lies on."""
        fine = np.zeros(len(points), dtype=np.float32)
        margin = float((self.high - self.low).max()) * 0.02

        def one(group):
            here = points[group]
            near = self._near(here.min(axis=0) - margin, here.max(axis=0) + margin)
            closest = np.stack([np.abs(form.shape.distance(here)) for form in near]).argmin(axis=0)
            fine[group] = np.array([form.shape.thin for form in near])[closest]
        _side_by_side(one, self._groups(points, margin * 4))
        return fine

    def told(self, points, size):
        """Of every point of the skin: the form it belongs to, and what the forms round it say about hair and colour."""
        forms = self.forms
        whose = np.zeros(len(points), dtype=np.int32)
        flow, coat = np.zeros((len(points), 3), np.float32), np.zeros((len(points), 3), np.float32)
        fur, shine = np.zeros(len(points), np.float32), np.zeros(len(points), np.float32)
        margin = size * 0.03
        index = {id(form): i for i, form in enumerate(forms)}
        wander = _wander(points, size * 0.05)

        def one(group):
            here = points[group]
            near = self._near(here.min(axis=0) - margin, here.max(axis=0) + margin)
            # What was cut out belongs to the cut only where it was cut.
            far = np.stack([np.abs(form.shape.distance(here)) + (form.soft * 0.25 if form.cut else 0) for form in near])
            closest = far.argmin(axis=0)
            whose[group] = np.array([index[id(form)] for form in near])[closest]
            blend = np.array([np.clip(form.soft * 0.35, form.shape.thin * 0.12, size * 0.02) for form in near])[:, None]
            weight = np.exp(-(far - far.min(axis=0)) * (1 + 0.5 * wander[group]) / blend) + 1e-12

            def share(says, power=1):
                """How much each form has to say at each point, among those that say anything."""
                much = weight ** power * np.array([says(form) for form in near], dtype=np.float32)[:, None]
                return much / np.maximum(much.sum(axis=0), 1e-30)
            for form, much in zip(near, share(lambda form: not form.cut)):
                flow[group] += (form.shape.along(here) if form.way is None else form.way) * much[:, None]
            for form, much in zip(near, share(lambda form: "fur" in form.told)):
                fur[group] += float(form.told.get("fur", 0.0)) * much
            for form, much in zip(near, share(lambda form: "shade" in form.told, 3)):  # Patches of colour have clearer borders than the length of the hair.
                if "shade" in form.told:
                    coat[group] += _marked(form, here, size) * much[:, None]
            for form, much in zip(near, share(lambda form: True, 2)):
                shine[group] += float(form.told.get("shine", 0.0)) * much
        _side_by_side(one, self._groups(points, size / 12))
        return whose, flow / np.maximum(_flat(flow), 1e-9)[:, None], fur, coat, shine


def _wander(points, size):
    """Soft chance from -1 to 1, so that no border of colour is a drawn line."""
    p, total = points / size, np.zeros(len(points), dtype=np.float32)
    for i, way in enumerate(((1.0, 0.7, 0.4), (-0.5, 1.1, 0.8), (0.9, -0.6, 1.2), (0.3, 1.4, -0.9))):
        total += np.sin(p @ np.array(way, dtype=np.float32) * (1 + 0.45 * i) + i * 1.7)
    return total / 4


def _marked(form, points, size):
    """The colour of a form with its markings: stripes across the way the hair lies, spots, or patches."""
    told = form.told
    plain = np.tile(np.array(told["shade"], dtype=np.float32), (len(points), 1))
    if "marking" not in told or "marking_shade" not in told:
        return plain
    wide = told.get("marking_size", size * 0.06)
    if told["marking"] == 'STRIPES':
        round_ = np.sin((form.shape.far_along(points) / wide + 0.45 * _wander(points, wide * 1.3) + 0.3 * _wander(points + 7, wide * 0.45)) * 2 * np.pi)
        ends = _wander(points + 3, wide * 1.1)  # A stripe begins and ends, it is no ring.
        much = np.clip((round_ - 0.25 - 0.55 * np.maximum(-ends, 0)) * 3.5, 0, 1)
    elif told["marking"] == 'SPOTS':
        cell = np.floor(points / wide)
        nearest = np.full(len(points), 9.0, dtype=np.float32)
        for step in np.stack(np.meshgrid(*[(-1, 0, 1)] * 3, indexing="ij"), axis=-1).reshape(-1, 3):
            here = cell + step
            seed = here @ np.array((127.1, 311.7, 74.7))
            chance = np.stack([np.modf(np.abs(np.sin(seed + k) * 43758.5453))[0] for k in (0.0, 1.3, 2.6)], axis=1)
            np.minimum(nearest, _flat(points / wide - here - chance), out=nearest)
        much = np.clip((0.40 + 0.1 * _wander(points, wide * 0.5) - nearest) * 9, 0, 1)
    else:
        much = np.clip((_wander(points, wide) + 0.25 * _wander(points + 5, wide * 0.3)) * 9, 0, 1)
    return plain + (np.array(told["marking_shade"], dtype=np.float32) - plain) * much[:, None]


def _labels(count, quads):
    """For each point the lowest number among all it hangs together with."""
    a, b = np.concatenate([quads[:, :2], quads[:, 1:3], quads[:, 2:]]).T
    label = np.arange(count)
    while True:
        least, new = np.minimum(label[a], label[b]), label.copy()
        np.minimum.at(new, label[a], least)
        np.minimum.at(new, label[b], least)
        for _ in range(3):
            new = new[new]
        if (new == label).all():
            return label
        label = new


def _without_crumbs(points, quads):
    """Leave out what broke off because it is thinner than a cell."""
    if not len(points):
        return points, quads
    label = _labels(len(points), quads)
    _names, whose, many = np.unique(label, return_inverse=True, return_counts=True)
    keep = many[whose] > max(many.max() * 0.004, 24)
    if keep.all():
        return points, quads
    return points[keep], (np.cumsum(keep) - 1)[quads[keep[quads[:, 0]]]]


def _piece(shape):
    """A closed piece of its own: a claw, a tooth, a horn. Returns points and faces."""
    if isinstance(shape, _Path):
        nodes, around, points = shape.nodes, 20, []
        across = np.array((shape.wide, 1, 1))
        tangents = np.gradient(nodes[:, :3], axis=0)
        side = np.cross(tangents[0], (1, 0, 0) if abs(tangents[0][0]) < 0.9 * np.linalg.norm(tangents[0]) else (0, 1, 0))
        turns = np.arange(around) / around * 2 * np.pi
        first, last = nodes[0], nodes[-1]
        rings = [(first[:3] - tangents[0] / max(np.linalg.norm(tangents[0]), 1e-9) * first[3] * c, first[3] * s, tangents[0]) for c, s in ((0.9, 0.44), (0.6, 0.8))]
        rings += [(node[:3], node[3], way) for node, way in zip(nodes, tangents)]
        rings += [(last[:3] + tangents[-1] / max(np.linalg.norm(tangents[-1]), 1e-9) * last[3] * c, last[3] * s, tangents[-1]) for c, s in ((0.6, 0.8), (0.9, 0.44))]
        for middle, radius, way in rings:
            way = way / max(np.linalg.norm(way), 1e-9)
            side = side - way * (side @ way)
            side = side / max(np.linalg.norm(side), 1e-9)
            other = np.cross(way, side)
            points.append(middle + (np.cos(turns)[:, None] * side + np.sin(turns)[:, None] * other) * radius * across)
        count = len(points)
        points = np.concatenate(points)
        faces = [[i * around + j, i * around + (j + 1) % around, (i + 1) * around + (j + 1) % around, (i + 1) * around + j] for i in range(count - 1) for j in range(around)]
        return points, faces + [list(range(around))[::-1], [(count - 1) * around + j for j in range(around)]]
    import bmesh
    form = bmesh.new()
    bmesh.ops.create_uvsphere(form, u_segments=32, v_segments=16, radius=1.0)
    points = np.array([v.co for v in form.verts]) * shape.radii
    faces = [[v.index for v in face.verts] for face in form.faces]
    form.free()
    return (points if shape.turn is None else points @ shape.turn.T) + shape.at, faces


class _Net:
    """Faces of four corners that can be split in four where the form is small. Every edge is split only once, whoever asks, so that no gap opens."""
    _FAR = 1 << 31

    def __init__(self, points, quads):
        self.points, self.quads = points, quads
        self.edges, self.middles = np.empty(0, np.int64), np.empty(0, np.int64)  # Edges that were split, in order, and the point in the middle of each.

    def _keys(self, quads):
        ends = np.sort(np.stack([quads, np.roll(quads, -1, axis=1)], axis=2), axis=2).astype(np.int64)
        return ends[:, :, 0] * self._FAR + ends[:, :, 1]

    def _split(self, keys):
        """The point in the middle of each edge, or -1."""
        if not len(self.edges):
            return np.full(keys.shape, -1, np.int64)
        at = np.minimum(np.searchsorted(self.edges, keys), len(self.edges) - 1)
        return np.where(self.edges[at] == keys, self.middles[at], -1)

    def split(self, chosen):
        """Split faces in four. Returns which points the new faces have."""
        keys = self._keys(self.quads[chosen])
        fresh = np.unique(keys[self._split(keys) < 0])
        count = len(self.points)
        ends = np.stack([fresh // self._FAR, fresh % self._FAR])
        edges, middles = np.concatenate([self.edges, fresh]), np.concatenate([self.middles, np.arange(len(fresh)) + count])
        order = np.argsort(edges)
        self.edges, self.middles = edges[order], middles[order]
        quads = self.quads[chosen]
        between, centre = self._split(keys), np.arange(len(quads)) + count + len(fresh)
        self.points = np.concatenate([self.points, (self.points[ends[0]] + self.points[ends[1]]) / 2, self.points[quads].mean(axis=1)])
        small = [np.stack([quads[:, i], between[:, i], centre, between[:, i - 1]], axis=1) for i in range(4)]
        self.quads = np.concatenate([*small, self.quads[~chosen]])
        new = np.zeros(len(self.points), bool)
        new[self.quads[:4 * len(quads)]] = True
        return new

    def even(self, some):
        """Let some points slide towards the middle of their neighbours, so that lines and small forms are drawn cleanly."""
        held = self._split(self._keys(self.quads))
        some = some.copy()
        some[held[held >= 0]] = False  # At the border to larger faces they stay in the middle of the edge.
        ends = np.concatenate([self.quads[:, [i, (i + 1) % 4]] for i in range(4)])
        count, many, total = len(self.points), np.zeros(len(self.points)), np.zeros((len(self.points), 3))
        for a, b in ((0, 1), (1, 0)):
            many += np.bincount(ends[:, a], minlength=count)
            for axis in range(3):
                total[:, axis] += np.bincount(ends[:, a], self.points[ends[:, b], axis], count)
        some &= many > 0
        self.points[some] += ((total[some] / many[some, None] - self.points[some]) * 0.5).astype(np.float32)

    def faces(self):
        """All faces. One with a smaller neighbour takes up the points of that neighbour's edge."""
        split = self._split(self._keys(self.quads))
        border = (split >= 0).any(axis=1)
        known = dict(zip(self.edges.tolist(), self.middles.tolist()))

        def along(a, b):
            middle = known.get(min(a, b) * self._FAR + max(a, b))
            return [a] if middle is None else along(a, middle) + along(middle, b)
        return self.quads[~border].tolist() + [[i for a, b in zip(quad, quad[1:] + quad[:1]) for i in along(a, b)] for quad in self.quads[border].tolist()]


# -----------------------------------------------------------------------------
# What is asked for

def _number(form, key, least, most, what):
    value = form[key]
    if not least < value <= most:
        raise ToolError("{:s}: {:s} has to be more than {:g} and at most {:g}".format(what, key, least, most))


def _checked(form):
    what = "the form of {!r}".format(form.get("part", "?"))
    if not str(form.get("part", "")).strip():
        raise ToolError("every form needs part, the name of what it is, such as 'snout'")
    if ("path" in form) == ("size" in form):
        raise ToolError("{:s} needs either path, points [x, y, z, radius] one after the other, or at and size, an egg".format(what))
    if "path" in form:
        if not form["path"] or any(len(p) != 4 for p in form["path"]):
            raise ToolError("{:s}: path is a list of [x, y, z, radius]".format(what))
        if min(p[3] for p in form["path"]) <= 0:
            raise ToolError("{:s}: every radius has to be more than 0".format(what))
        if "wide" in form:
            _number(form, "wide", 0.05, 20, what)
    elif "at" not in form or min(form["size"]) <= 0:
        raise ToolError("{:s}: an egg needs at, its middle, and size, its full [width, depth, height], all more than 0".format(what))
    if form.get("mirror") and not form.get("cut"):
        points = [p[0] for p in form["path"]] if "path" in form else [form["at"][0]]
        if min(points) < -1e-6 and max(points) > 1e-6:
            raise ToolError("{:s} is mirrored, so it has to stay on one side of x = 0".format(what))
    return dict(form)


def _shaded(forms):
    from . import details
    for form in forms:
        if "color" in form:
            form["shade"] = [round(float(v), 4) for v in details._color(form["color"])[:3]]
        if "marking_color" in form:
            form["marking_shade"] = [round(float(v), 4) for v in details._color(form["marking_color"])[:3]]
    named = {}
    for form in forms:  # What is not said of a form is as it is elsewhere on that part, or else on the largest.
        for key in ("shade", "fur", "marking", "marking_shade", "marking_size"):
            if key in form:
                named.setdefault((form["part"], key), form[key])
    for key, plain in (("shade", None), ("fur", None)):
        usual = next((form[key] for form in forms if key in form), plain)
        for form in forms:
            if key not in form and not form.get("cut"):
                value = named.get((form["part"], key), usual)
                if value is not None:
                    form[key] = value
                if key == "shade":
                    form.update({word: named[form["part"], word] for word in ("marking", "marking_shade", "marking_size") if (form["part"], word) in named})
    return forms


def _lids(eye):
    """The forms round an eye: a mound that holds the ball, and the opening between the lids."""
    at, radius = np.array(eye["at"], dtype=float), eye["radius"]
    look = _look(eye)
    side = np.cross(look, (0, 0, 1.0))
    side /= max(np.linalg.norm(side), 1e-9)
    up = np.cross(side, look)
    slant, wide, high = math.tan(math.radians(eye.get("slant", 8))), eye.get("wide", 1.0), eye.get("open", 1.0)
    if side[0] < 0:
        side = -side
    front = at + look * radius * 1.08

    def on(across, over, thick):
        return [*(round(float(v), 5) for v in front + (side * across + up * (over + across * slant) - look * abs(across) ** 1.6 * 0.42 / max(radius, 1e-9) ** 0.6 * 1.0) * 1.0), round(thick, 5)]
    r = radius
    opening = [on(-1.02 * wide * r, -0.10 * r, 0.10 * r), on(-0.5 * wide * r, 0.0, 0.42 * r * high), on(0.05 * r, 0.03 * r, 0.6 * r * high), on(0.55 * wide * r, 0.02 * r, 0.44 * r * high), on(1.0 * wide * r, 0.02 * r, 0.10 * r)]
    both = {"mirror": True} if abs(at[0]) > 1e-6 else {}
    return [
        {"part": "eyelids", "at": [round(float(v), 5) for v in at], "size": [radius * 2.44] * 3, "soft": radius * 0.9, **both},
        {"part": "eye opening", "path": opening, "cut": True, "soft": radius * 0.16, "fur": 0.0, "shine": 0.7, "shade": [0.012, 0.009, 0.008], **both}]


def _look(eye):
    look = np.array(eye.get("look", (0.4 if eye["at"][0] > 0 else -0.4 if eye["at"][0] < 0 else 0, -1, 0)), dtype=float)
    long = np.linalg.norm(look)
    if long < 1e-9:
        raise ToolError("look, the direction an eye looks in, cannot be nothing")
    return look / long


def _eyes(body, eyes, fit):
    from . import person
    names = []
    from . import skeleton
    rig = skeleton.mover(body)
    for old in [child for child in (*body.children, *(rig.children if rig is not None else ())) if child.get(MADE) == "eye"]:
        mesh = old.data
        bpy.data.objects.remove(old)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    for i, eye in enumerate(eyes):
        for side in ((1, -1) if abs(eye["at"][0]) > 1e-6 else (1,)):
            word = {1: "left", -1: "right"}[1 if eye["at"][0] * side > 0 else -1] if abs(eye["at"][0]) > 1e-6 else "middle"
            name = "{:s} {:s} eye{:s}".format(body.name, word, " {:d}".format(i + 1) if i else "")
            import bmesh
            ball, form = bpy.data.meshes.new(name), bmesh.new()
            bmesh.ops.create_uvsphere(form, u_segments=64, v_segments=32, radius=eye["radius"] * fit)
            form.to_mesh(ball)
            form.free()
            ball.shade_smooth()
            thing = bpy.data.objects.new(name, ball)
            thing.parent, thing[MADE] = body, "eye"
            thing.location = Vector(eye["at"]) * fit
            thing.location.x *= side
            look = _look(eye) * (side, 1, 1)
            thing.rotation_mode = 'QUATERNION'
            thing.rotation_quaternion = Vector(look).to_track_quat('-Y', 'Z')
            ball.materials.append(person.animal_eye(name, eye["radius"] * fit, eye.get("shade", (0.10, 0.045, 0.012)), eye.get("pupil", "ROUND"), eye.get("iris", 1.7)))
            bpy.context.scene.collection.objects.link(thing)
            names.append(thing.name)
    return names


def _coat_material(name):
    """Skin under a coat, or skin that is bare: it takes its colour from the parts."""
    from . import details
    material = bpy.data.materials.new(name)
    tree = material.node_tree
    new, link = details._nodes(tree)
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    coat, place = new("Attribute"), new("TexCoord")
    coat.attribute_name = COAT
    speckle, tone = new("TexNoise", in_Scale=9.0, in_Detail=6.0), new("MapRange", in_From_Min=0.3, in_From_Max=0.7, in_To_Min=0.72, in_To_Max=1.25)
    link(place.outputs["Object"], speckle.inputs["Vector"])
    link(speckle.outputs[0], tone.inputs["Value"])
    mix = new("Mix", data_type='RGBA', blend_type='MULTIPLY')
    mix.inputs[0].default_value = 1.0
    link(coat.outputs["Color"], mix.inputs[6])
    link(tone.outputs[0], mix.inputs[7])
    link(mix.outputs[2], shader.inputs["Base Color"])
    wet, dull = new("Attribute"), new("MapRange", in_To_Min=0.62, in_To_Max=0.16)
    wet.attribute_name = SHINE
    link(wet.outputs["Fac"], dull.inputs["Value"])
    link(dull.outputs[0], shader.inputs["Roughness"])
    shader.inputs["Subsurface Weight"].default_value = 0.08
    grain, bump = new("TexVoronoi", in_Scale=260.0), new("Bump", in_Strength=0.25, in_Distance=0.0006)
    link(place.outputs["Object"], grain.inputs["Vector"])
    link(grain.outputs["Distance"], bump.inputs["Height"])
    link(bump.outputs[0], shader.inputs["Normal"])
    return material


def _written(mesh, body, points, fit, size, pieces):
    """Give the skin what the forms know, and the pieces that stand in it their own. Returns which form each point is of."""
    whose, flow, fur, coat, shine = body.told(points, size)
    for i, (form, many) in enumerate(pieces):
        whose = np.concatenate([whose, np.full(many, len(body.forms) + i, np.int32)])
        flow, fur = np.concatenate([flow, np.tile(np.float32((0, 0, -1)), (many, 1))]), np.concatenate([fur, np.zeros(many, np.float32)])
        coat = np.concatenate([coat, np.tile(np.float32(form.told.get("shade", (0.5, 0.45, 0.36))), (many, 1))])
        shine = np.concatenate([shine, np.full(many, form.told.get("shine", 0.6), np.float32)])
    for name, kind, values in ((FLOW, 'FLOAT_VECTOR', flow), (FUR, 'FLOAT', fur * fit), (SHINE, 'FLOAT', shine),
                               (COAT, 'FLOAT_COLOR', np.concatenate([coat, np.ones((len(coat), 1), np.float32)], axis=1))):
        attribute = mesh.attributes.get(name) or mesh.attributes.new(name, kind, 'POINT')
        attribute.data.foreach_set({'FLOAT_VECTOR': "vector", 'FLOAT': "value", 'FLOAT_COLOR': "color"}[kind], values.astype(np.float32).ravel())
    return whose


def _of(name):
    obj = bpy.context.scene.objects.get(name)
    if obj is None:
        return None, None
    if KEPT not in obj:
        raise ToolError("there already is an object called {!r}, and it was not made with form_body".format(name))
    return obj, json.loads(obj[KEPT])


def _touched(obj):
    """Whether somebody has worked on the skin since it was made."""
    mesh = obj.data
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    return obj.get(MADE) != _mark(points)


def _mark(points):
    return "{:d} {:.4f}".format(len(points) // 3, float(np.abs(points.astype(np.float64)).sum()))


def _plain(part, forms):
    """The name of a part without its side, which only the finished body has."""
    names = {form["part"].lower() for form in forms}
    word = part.lower().strip()
    for side in (" left", " right"):
        if word not in names and word.endswith(side) and word[:-len(side)] in names:
            return word[:-len(side)]
    return word


def _one_of_each(eyes):
    """Eyes come in pairs by themselves: without those that stand where another one is mirrored."""
    kept = []
    for eye in eyes:
        if not any(math.dist((abs(eye["at"][0]), *eye["at"][1:]), (abs(other["at"][0]), *other["at"][1:])) < eye["radius"] for other in kept):
            kept.append(eye)
    return kept


def _recoloured(obj, told, fit):
    """Another colour takes nothing away from the shape, also not what was sculpted since."""
    forms = _shaded([dict(form) for form in told["forms"]])
    for eye in told["eyes"]:
        forms += _lids(eye)
    body, mesh = Body(forms, stands=told.get("stands", False)), obj.data
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3) / fit
    pieces = [(form, len(_piece(form.shape)[0])) for form in body.apart]
    if len(points) != int(str(obj[MADE]).split()[0]):
        pieces = []  # They are no longer known among so many others.
    skin = len(points) - sum(many for _form, many in pieces)
    _written(mesh, body, points[:skin], fit, float((body.high - body.low).max()), pieces)
    mesh.update()
    obj[KEPT] = json.dumps(told)
    return "gave {:s} its new colours; its shape is as it was".format(one_line(obj.name)) + _old_coat(obj)


def _old_coat(obj):
    coat = bpy.context.scene.objects.get(obj.name + " fur")
    return "\nIts fur still is the old one: call add_hair FUR again" if coat is not None else ""


def form_body(args):
    """The tool ``form_body``."""
    name = args.get("name") or args.get("like", "Body").replace("_", " ").capitalize()
    obj, before = _of(name)
    given = [_checked(form) for form in args.get("forms", ())]
    if before is None:
        told = animals.like(args["like"]) if "like" in args else {"forms": [], "eyes": [], "tall": 0.0}
    elif "like" in args and args["like"] != before.get("like"):
        raise ToolError("{:s} is there already. Give a new name for another animal".format(one_line(name)))
    else:
        told = before
    from . import skeleton
    rig = skeleton.mover(obj)
    if rig is not None and ("height" in args or "location" in args):
        raise ToolError("{:s} has a skeleton already: its height stays as it is. To put it somewhere else use update_object, or act with WALK".format(one_line(name)))
    only_colors = obj is not None and "colors" in args and not any(key in args for key in ("forms", "eyes", "remove", "height", "detail", "stands", "location", "again"))
    if obj is not None and not only_colors and _touched(obj) and not args.get("again"):
        raise ToolError("{:s} was worked on after its forms had been melted together (sculpted, edited or posed), and that would be lost. Go on with sculpt and edit_part, or say "
                        "again: true to begin anew from its forms".format(one_line(name)))
    fit = told.get("fit", 1.0)
    if fit != 1.0 and "height" not in args and given:  # The forms of a ready-made animal are kept at its usual size.
        given = [_sized(form, 1 / fit) for form in given]
    gone = {_plain(word, told["forms"]) for word in args.get("remove", ())}
    unknown = gone - {form["part"].lower() for form in told["forms"]}
    if unknown:
        raise ToolError("{:s} has no part called {:s}; its parts: {:s}".format(one_line(name), ", ".join(sorted(unknown)), ", ".join(dict.fromkeys(f["part"] for f in told["forms"]))))
    fresh = {form["part"].lower() for form in given}
    told["forms"] = [form for form in told["forms"] if form["part"].lower() not in gone | fresh] + given
    for part, color in args.get("colors", {}).items():
        those = [form for form in told["forms"] if form["part"].lower() == _plain(part, told["forms"])]
        if not those:
            raise ToolError("{:s} has no part called {!r}; its parts: {:s}".format(one_line(name), part, ", ".join(dict.fromkeys(f["part"] for f in told["forms"]))))
        for form in those:
            form["color"] = color
    if "eyes" in args:
        from . import details
        told["eyes"] = _one_of_each([dict(eye) for eye in args["eyes"]])
        for eye in told["eyes"]:
            if eye["radius"] <= 0:
                raise ToolError("the radius of an eye has to be more than 0")
            if "color" in eye:
                eye["shade"] = [round(float(v), 4) for v in details._color(eye["color"])[:3]]
            if fit != 1.0 and "height" not in args:
                eye["at"], eye["radius"] = [v / fit for v in eye["at"]], eye["radius"] / fit
    if not any(not form.get("cut") for form in told["forms"]):
        raise ToolError("say what it is like, or give forms: at least one that is not cut")
    if "stands" in args:
        told["stands"] = args["stands"]
    if len(told["forms"]) > _MOST:
        raise ToolError("at most {:d} forms. Finer things are for sculpt and for objects of their own".format(_MOST))
    if only_colors:
        return _recoloured(obj, told, fit)
    forms = _shaded([dict(form) for form in told["forms"]])
    for eye in told["eyes"]:
        forms += _lids(eye)
    body = Body(forms, stands=told.get("stands", False))
    extent = body.high - body.low
    size = float(extent.max())
    if "height" in args:
        if args["height"] <= 0:
            raise ToolError("height has to be more than 0")
        fit = args["height"] / (told.get("tall") or float(extent[2]))
    thinnest = min(f.shape.thin for f in body.forms if not f.cut)
    voxel = args.get("detail", min(max(thinnest * 1.1, size / 400), size / 230) * fit) / fit
    if not size / 700 <= voxel <= size / 25:
        raise ToolError("detail is how far the points lie apart: between {:s} and {:s} m for this body".format(figure(size * fit / 700), figure(size * fit / 25)))
    points, quads = body.skin(voxel)
    if not len(points):
        raise ToolError("nothing is left of it: the cuts take everything away")
    loose = len(np.unique(_labels(len(points), quads)))
    net, cell = _Net(body.onto(points, voxel), quads), voxel
    fresh = np.ones(len(quads), bool)
    for _ in range(3):  # Small forms need small faces.
        chosen = fresh.copy()
        chosen[fresh] = cell > body.fineness(net.points[net.quads[fresh]].mean(axis=1)) / 2.5
        near = np.zeros(len(net.points), bool)
        near[net.quads[chosen]] = True
        chosen |= near[net.quads].any(axis=1) & fresh
        if not near.any() or len(net.points) + 3 * int(chosen.sum()) > min(room.points(), 1_500_000):
            break
        moved, cell = net.split(chosen), cell / 2
        fresh = np.arange(len(net.quads)) < 4 * int(chosen.sum())
        for _again in range(2):
            net.even(moved)
            net.points[moved] = body.onto(net.points[moved], cell * 2)
    points = net.points
    lift = -float(points[:, 2].min()) if told.get("tall") else 0.0
    corners, pieces, all_faces, start = [points], [], net.faces(), len(points)
    for form in body.apart:
        more, faces = _piece(form.shape)
        corners.append(more.astype(np.float32))
        all_faces += [[i + start for i in face] for face in faces]
        pieces.append((form, len(more)))
        start += len(more)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((np.concatenate(corners) * fit).astype(np.float64), [], all_faces)
    mesh.update()
    mesh.shade_smooth()
    whose = _written(mesh, body, points, fit, size, pieces)
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        obj.location = args.get("location", (0, 0, 0))
        obj.location.z += lift * fit
        bpy.context.scene.collection.objects.link(obj)
        mesh.materials.append(_coat_material(name + " skin"))
        how = "made"
    else:
        old = obj.data
        for material in old.materials:
            mesh.materials.append(material)
        obj.vertex_groups.clear()
        obj.data = mesh
        if not old.users:
            bpy.data.meshes.remove(old)
        if "location" in args:
            obj.location = args["location"]
        how = "formed anew"
    parts, all_forms = {}, body.forms + body.apart
    for i, form in enumerate(all_forms):
        parts.setdefault(form.part, []).append(i)
    lost = []
    for part, those in parts.items():
        found = np.flatnonzero(np.isin(whose, those))
        if len(found):
            obj.vertex_groups.new(name=part).add(found.tolist(), 1.0, 'REPLACE')
        elif part not in {"eyelids left", "eyelids right", "eye opening left", "eye opening right"}:
            lost.append(part)
    told.update({"fit": fit, **({"like": args["like"]} if "like" in args else {})})
    obj[KEPT] = json.dumps(told)
    flat = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", flat)
    obj[MADE] = _mark(flat)
    eyes = _eyes(obj, told["eyes"], fit)
    if rig is not None:
        from . import beasts
        beasts.tie(rig, obj)
    bpy.context.view_layer.update()
    where = {}
    base = obj.matrix_world.translation
    for form in all_forms:
        if not form.cut and not form.part.endswith(" right") and form.part not in where:
            where[form.part] = (np.array(form.shape.nodes[0][:3]) if isinstance(form.shape, _Path) else form.shape.at) * fit + np.array(base)
    result = "{:s} {:s} from {:d} forms: one closed skin of {:d} points, {:s} wide, {:s} long, {:s} high, facing -Y{:s}. Its parts can be named in edit_part, select_mesh and colors. Where each begins " \
        "(left side; the right has the opposite x):\n{:s}".format(
            how, one_line(obj.name), len(forms), len(mesh.vertices), *(figure(float(v) * fit) + " m" for v in extent), " with " + " and ".join(map(one_line, eyes)) if eyes else "",
            "\n".join("- {:s}: {!s}".format(one_line(part), [round(float(v), 4) for v in place]) for part, place in where.items()))
    if any(form.get("fur") for form in forms):
        result += "\nadd_hair with kind FUR and count, and nothing else, now grows its coat: each part has its own length, colour, thickness and direction"
    result += _old_coat(obj)
    if loose > 1:
        result += "\nWARNING: it is in {:d} loose pieces. Forms that belong together have to overlap".format(loose)
    if lost:
        result += "\nWARNING: nothing is seen of {:s}: hidden inside other forms".format(", ".join(map(one_line, lost)))
    return result


def _sized(form, by):
    form = dict(form)
    if "path" in form:
        form["path"] = [[v * by for v in p] for p in form["path"]]
    else:
        form["at"], form["size"] = [v * by for v in form["at"]], [v * by for v in form["size"]]
    for key in ("soft", "fur"):
        if key in form:
            form[key] = form[key] * by
    return form

