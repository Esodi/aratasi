# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Does the work hold up? Asked by the program whenever the assistant says it has finished.

First come tests that measure the scene, so they do not depend on the model's own
opinion: does something hang in the air, sink into what carries it, turn its inside
out, stand still although it should move, or change although nobody asked? What they
find goes back to the model to put right, and the tests run again. When they find
nothing, the model compares what is really there with the request once more.

It ends: after :data:`ROUNDS` tries, or as soon as a try changes nothing about what
was found. What was left as it is, is not said to the model again. What is left over
is told to the person, not hidden.
"""

import contextlib
import json
import math
import os
import re

import bpy
import numpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .. import copies, desk, doctor, lighting, motion, project, state
from . import attach, details, effects, experts, face, feedback, filming, folds, footage, healing, labels, land, meshes, mixing, originals, plan, pointing, precision, realism, repeating, skeleton, style, timeline, tools, wardrobe
from .base import FIRST, alike, one_line, rounded, touch

ROUNDS = 3  # Times the findings of the tests are sent back.
REVIEWS = 2  # Times the model is asked to compare the result with the request.
_GROUND = re.compile(r"ground|floor|terrain|grass|lawn|street|plaza|pavement|water|island|plinth|platform|foundation|carpet|"
                     r"(?<![a-z])(?:sea|lake|land|sand|snow|field|road|square|slab|stage|rug|mat|base)(?![a-z])", re.I)  # What things stand on.
_OF_ONE = {"air", "under", "sunk", "tips", "hidden", "footing"}  # Faults that are told of one thing.
_MOST = 150_000_000  # Pairs of a changed shape and another one that are compared. That takes a few seconds.
_BIG_MESH = 60_000  # Points. Of larger ones only the box around them is compared.

# A request to take lines of a face away, and which places of a figure such words mean.
_TAKE_AWAY = re.compile(r"\b(remov\w+|get rid of|eras\w+|smooth\w*|soften\w*|reduc\w+|tak\w+ (?:away|out|off)|lose|delete|clear|fix|without|no more|less)\b", re.I)
_LINES = (
    (r"(cheek|smile|laugh\w*)[ -]?(line|fold|crease|wrinkle)s?|naso-?labial|nose[ -]to[ -]mouth|nose[ -]?folds?", ('NOSE_FOLDS',)),
    (r"marionette|mouth[ -](line|fold|wrinkle)s?", ('MOUTH_LINES',)),
    (r"forehead[ -]?(line|fold|crease|wrinkle)s?|(line|wrinkle)s? (on|across) (the |his |her |their )?forehead", ('FOREHEAD_LINES',)),
    (r"frown[ -]?(line|crease)s?|(line|wrinkle)s? between (the |his |her |their )?(eye)?brows", ('FROWN_LINES',)),
    (r"under[ -]?eye|eye[ -]?bags?|bags under", ('UNDER_EYES',)),
    (r"crow'?s?[ -]?feet|eye[ -](line|wrinkle)s", ('CROWS_FEET',)),
    (r"neck[ -]?(line|fold|crease|wrinkle)s", ('NECK_LINES',)),
    (r"wrinkles?", ('NOSE_FOLDS', 'MOUTH_LINES', 'FOREHEAD_LINES', 'FROWN_LINES', 'UNDER_EYES', 'CROWS_FEET')))
_SMALL = re.compile(r"\b(a (little|bit|touch|tad|hair)|slightly|somewhat)\b", re.I)
_AIRBORNE = re.compile(
    r"\b(float\w*|hover\w*|fl(y|ies|ying)|hang\w*|air|sky|above|ceiling|wall|orbit\w*|space|planets?|clouds?|birds?|moon|"
    r"sun|stars?|balloons?|drones?|rain\w*|snow\w*|fall\w*|drop\w*|levitat\w*|abstract|bubbles?)\b", re.I)
_MOVING = re.compile(r"\b(animat\w+|bounces?|bouncing|spins?|jumps?|hops?|wobbles?|swinging|spinning|jumping|walking|runs|running|waving|danc\w+|walks? (?:to|up|down|over|around|across|through|towards?)|sits? down|stands? up)\b", re.I)
_TASK = re.compile(
    r"^\s*(please\s+|now\s+|then\s+|and\s+|ok(ay)?,?\s+|can you\s+|could you\s+)*(make|add|create|build|put|move|turn|rotate|change|"
    r"remove|delete|animate|model|sculpt|paint|colou?r|light|give|let|play|compose|narrate|set|scale|resize|raise|lower|fix|bring|place)\b", re.I)
# Words that ask for something to be heard, each with what kind of sound that is.
_TO_HEAR = (
    ("music", 'MUSIC', re.compile(r"\b(music|soundtrack|melody|song)\b", re.I)),
    ("speech", 'SPEECH', re.compile(r"\b(narrat\w+|voice-?\s?over|tts|text[- ]to[- ]speech|dialogu?e|(?:says?|saying|tells?|asks?|shouts?|speaks?|talks?)\b[^.!?\n]{0,30}[\"\u201c\u2018':])", re.I)),
    ("sound", "", re.compile(r"\b(sounds? (?:of|effects?)|sound ?effects?|footsteps?|with sounds?|add (?:some )?sounds?|audio)\b", re.I)))
_SAYS = re.compile(r"\b(says?|saying|speaks?|speaking|talks?|talking|tells?|asks?|answers?|greets?|whispers?|shouts?)\b", re.I)
_NARRATED = re.compile(r"\b(narrat\w*|voice[- ]?over|off[- ]screen|commentary|speaker)\b", re.I)
_FILM = re.compile(r"\b(films?|movie|video|footage|trailer|commercial|cinematic|music clip)\b(?! (?:grain|strip|camera))", re.I)
_NOT_HEARD = re.compile(r"\b(no|without|remove|delete|mute|silent)\b[^.!?\n]{0,24}\b(sounds?|music|audio|voices?|speech)\b", re.I)

# Numbers in the request itself, which the result can be held against.
_AMOUNT = r"(?P<number>\d+(?:[.,]\d+)?)\s*(?P<unit>mm|cm|km|m|millimet\w+|centimet\w+|kilomet\w+|met(?:er|re)s?|inch(?:es)?|feet|foot|ft|yards?|miles?|%|percent)(?!\w)"
_UNITS = (("mm", 0.001), ("milli", 0.001), ("cm", 0.01), ("centi", 0.01), ("km", 1000.0), ("kilo", 1000.0), ("mile", 1609.344),
          ("in", 0.0254), ("f", 0.3048), ("yard", 0.9144), ("m", 1.0))  # By how the word begins.
_MORE = {"taller": 1, "higher": 1, "longer": 1, "wider": 1, "thicker": 1, "deeper": 1, "bigger": 1, "larger": 1,
         "shorter": -1, "lower": -1, "narrower": -1, "thinner": -1, "shallower": -1, "smaller": -1}
_BY_MORE = (re.compile(_AMOUNT + r"\s+(?P<how>" + "|".join(_MORE) + r")\b", re.I),
            re.compile(r"\b(?P<how>" + "|".join(_MORE) + r")\s+by\s+" + _AMOUNT, re.I))
_THIS_BIG = re.compile(_AMOUNT + r"\s+(?P<how>thick|tall|high|wide|long|deep|across|in diameter)\b", re.I)
_THIS_OPEN = (re.compile(_AMOUNT + r"\s+(?:inside|inner|internal|interior)\b", re.I),
              re.compile(r"\b(?:inside|inner|internal|interior)\s+(?:diameter|width)\s+(?:of\s+|is\s+|=\s*|:\s*)?" + _AMOUNT, re.I))
_THIS_FAR = re.compile(r"\b(?:move|shift|raise|lift|lower|push|slide)\b[^.,;]{0,60}?\b" + _AMOUNT, re.I)
_THIS_TURN = re.compile(r"\b(?:turn|rotate|tilt)\b[^.,;]{0,60}?\b(?P<number>\d+(?:[.,]\d+)?)\s*(?:degrees?\b|\u00b0)", re.I)

# Whether the look of things matters in a request, and whether it says that it does not.
_LOOKS = re.compile(r"\b(colou?r\w*|materials?|textur\w+|realis\w+|photo\w*|paint\w*|wood\w*|metal\w*|glass|stone|marble|leather|fabric|gold\w*|"
                    r"red|blue|green|yellow|orange|purple|pink|brown|black|white|grey|gray|silver|transparent|shiny|"
                    r"films?|movie|video|render\w*|scene|beautiful|detailed|high quality)\b", re.I)
_ONLY_FORM = re.compile(r"\b(no|without|skip|ignore|leave out|untextured|don'?t (?:add|give|use))\b[^.!?\n]{0,24}\b(materials?|textures?|colou?rs?)\b|\buntextured\b|\bclay\b|"
                        r"\b(only|just)\b[^.!?\n]{0,16}\b(shape|form|mesh|model|geometry)\b|\b(remove|delete|take (?:off|away))\b[^.!?\n]{0,24}\b(materials?|textures?|colou?rs?)\b", re.I)
_NOT_SHOWN = re.compile(r"cut(?:ter|out)|collision|proxy|helper|guide|(?<![a-z])(?:hole|tool)s?(?![a-z])", re.I)

_HEAD = "(This is aratasi checking the work. The person did not write it and does not see it.)\n"


# -----------------------------------------------------------------------------
# What there is

def _length(value):
    return "{:.6g} m".format(value)


def _capital(text):
    return text[:1].upper() + text[1:]


def _listed(names, most=4):
    names = [one_line(name) for name in names]
    rest = len(names) - most
    return ", ".join(names[:most]) + (" and {:d} more".format(rest) if rest > 0 else "")


def _shows(obj):
    """Not a helper, such as a hidden shape that only cuts a hole."""
    return obj.visible_get() and not obj.hide_render and obj.display_type not in {'WIRE', 'BOUNDS'}


# -----------------------------------------------------------------------------
# The tests. Each returns sentences a model can act on, with the numbers in them, by what is wrong with which thing.

def _without_material(obj):
    """The share of the surface that has no material; None for what has no surface."""
    if obj.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} or obj.type == 'CURVE' and not (obj.data.bevel_depth or obj.data.extrude or obj.data.bevel_object):
        return None
    if obj.type == 'MESH' and not len(obj.data.polygons) and not obj.modifiers:
        return None
    slots = [slot.material is not None for slot in obj.material_slots]
    if not any(slots) and any(modifier.type == 'NODES' for modifier in obj.modifiers):  # They can bring materials along.
        there = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        slots = [material is not None for material in getattr(there.data, "materials", ())]
        if copies.TAG in obj or not len(getattr(there.data, "polygons", ())):
            return None  # It only shows other things again, and those are looked at themselves.
        return 0.0 if any(slots) else 1.0
    if not any(slots):
        return 1.0
    if all(slots) or obj.type != 'MESH' or not len(obj.data.polygons):
        return 0.0
    index, area = numpy.zeros(len(obj.data.polygons), numpy.int32), numpy.zeros(len(obj.data.polygons), numpy.float32)
    obj.data.polygons.foreach_get("material_index", index)
    obj.data.polygons.foreach_get("area", area)
    return float(area[~numpy.array(slots)[numpy.minimum(index, len(slots) - 1)]].sum() / max(area.sum(), 1e-12))


class _Touching:
    """Which of ``shapes``, as (low, high) rows, touch or overlap. Worked out for one at a time, so that thousands are no trouble."""

    def __init__(self, shapes):
        self.low = numpy.array([tuple(s[0]) for s in shapes])
        self.high = numpy.array([tuple(s[1]) for s in shapes])
        size = self.high - self.low
        span = (self.high.max(axis=0) - self.low.min(axis=0)).max()
        # What counts as no distance at all: two millimetres, and less for small things or a small scene.
        self.fine = numpy.minimum(size.max(axis=1) * 0.05, min(0.002, span * 0.01))
        self._slack = self.fine / 2 + 0.005 * size.min(axis=1)
        self._found = {}

    def gaps(self, i):
        """How far each of the others is from ``i``."""
        return numpy.maximum(self.low[i] - self.high, self.low - self.high[i]).max(axis=1)

    def __getitem__(self, i):
        """The numbers of what touches ``i``, itself left out."""
        if i not in self._found:
            near = numpy.nonzero(self.gaps(i) <= numpy.maximum(self._slack, self._slack[i]))[0].tolist()
            self._found[i] = [j for j in near if j != i]
        return self._found[i]


class _Item:
    """A thing to be judged by where it is: an object, or one of the separate pieces joined into it."""

    def __init__(self, label, owner, low, high, points, *, piece=False):
        self.label, self.owner, self.low, self.high = label, owner, low, high
        self.size = high - low
        self.points = points  # In the world, or None if they were not read.
        self.piece = piece
        self.fine = 0.002

    def flat_top(self, low, high):
        """Whether its top is flat over the ground from ``low`` to ``high``, so that something can stand there."""
        if self.points is None:
            return False
        top = self.points[self.points[:, 2] > self.high.z - self.fine - 0.01 * self.size.z]
        near = 0.02 * max(self.size.x, self.size.y)
        return all(top[:, i].min() - near <= low[i] and high[i] <= top[:, i].max() + near for i in (0, 1))


def _points(obj):
    mesh = obj.data
    points = numpy.empty(len(mesh.vertices) * 3, dtype=numpy.float32)
    mesh.vertices.foreach_get("co", points)
    matrix = numpy.array(obj.matrix_world)
    return points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]


def _pieces(obj):
    """The points of each separate piece of a mesh, or nothing if it is all one, or too much to tell."""
    mesh = obj.data
    count = len(mesh.vertices)
    if not 6 <= count <= 20_000 or any(m.type in {'MIRROR', 'ARRAY', 'NODES', 'REMESH', 'SKIN'} for m in obj.modifiers):
        return []
    ends = numpy.empty(len(mesh.edges) * 2, dtype=numpy.int32)
    mesh.edges.foreach_get("vertices", ends)
    leader = list(range(count))

    def lead(i):
        while leader[i] != i:
            leader[i] = leader[leader[i]]
            i = leader[i]
        return i

    for a, b in ends.reshape(-1, 2).tolist():
        leader[lead(a)] = lead(b)
    leaders = numpy.array([lead(i) for i in range(count)])
    apart = numpy.unique(leaders)
    if not 2 <= len(apart) <= 40:
        return []
    points = _points(obj)
    return [points[leaders == one] for one in apart if (leaders == one).sum() > 2]


class _Ground:
    """What things stand on: the floor at z 0, or the land of an outdoor scene and its water."""

    def __init__(self):
        self.land = land.of(bpy.context.scene)
        self.far = next((o for o in bpy.context.scene.objects if o.get(lighting.AROUND) == "FAR LAND"), None) if self.land is not None else None
        self.water = max((o.matrix_world.translation.z for o in bpy.context.scene.objects if o.get(lighting.AROUND) == "SEA"), default=-math.inf)
        self._known = {}

    def under(self, item):
        """The lowest and the highest ground under a thing."""
        if self.land is None:
            return 0.0, 0.0
        if id(item) not in self._known:
            heights = []
            for a in (0.5, 0.02, 0.98):
                for b in (0.5, 0.02, 0.98):
                    x, y = item.low.x + a * item.size.x, item.low.y + b * item.size.y
                    z = land.height_at(self.land, x, y)
                    z = land.height_at(self.far, x, y) if z is None and self.far is not None else z
                    heights.append(0.0 if z is None else z)
            self._known[id(item)] = min(heights), max(heights)
        return self._known[id(item)]

    def buried(self, item):
        """How deep even the highest-lying of its feet is in the ground, and how high the ground is there."""
        if self.land is None or item.points is None:
            low = self.under(item)[0]
            return low - item.low.z, low
        feet = item.points[item.points[:, 2] < item.low.z + 1.5 * item.fine + 0.005 * item.size.z]
        feet = feet[numpy.linspace(0, len(feet) - 1, min(len(feet), 24)).astype(int)]
        rows = []
        for x, y, z in feet.tolist():
            level = land.height_at(self.land, x, y)
            level = land.height_at(self.far, x, y) if level is None and self.far is not None else level
            rows.append(((level or 0.0) - z, level or 0.0))
        return min(rows)

    def carries(self, item):
        """Whether it stands on the ground, or swims."""
        return item.low.z <= max(self.under(item)[1], self.water if self.land is not None else 0.0) + item.fine + 0.01 * item.size.z

    def level(self, item):
        low, high = self.under(item)
        return high - low <= 1.5 * item.fine


def _grown(obj):
    """Trees and rocks: their foot is in the ground, and they lean."""
    return bool(obj.get("aratasi_plant") or obj.get("aratasi_grown"))


def _items(names, state, changed):
    items = []
    for name in names:
        obj = bpy.context.scene.objects[name]
        if obj.type != 'MESH' or not obj.data.polygons or obj.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA", "STUDIO"}:
            continue  # The land is what the others are measured from.
        pieces = _pieces(obj) if name in changed else []
        for i, points in enumerate(pieces):
            low, high = Vector(points.min(axis=0)), Vector(points.max(axis=0))
            items.append(_Item("piece {:d} of {:s} ({:.6g} by {:.6g} by {:.6g} high)".format(
                i + 1, one_line(name), *(high - low)), name, low, high, points, piece=True))
        if not pieces:
            items.append(_Item(one_line(name), name, state[name]["low"], state[name]["high"],
                               _points(obj) if len(obj.data.vertices) <= _BIG_MESH else None))
    return items


_ADDS_SHAPE = frozenset(('MIRROR', 'ARRAY', 'NODES', 'SCREW', 'SKIN', 'REMESH', 'BUILD', 'CLOTH', 'SOFT_BODY', 'FLUID', 'ARMATURE', 'CURVE'))


def _weight(obj):
    """``(volume, its centre)`` of a mesh in the world. A surface without a volume weighs next to nothing."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    corners = numpy.empty(len(mesh.loop_triangles) * 3, dtype=numpy.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    a, b, c = _points(obj)[corners].reshape(-1, 3, 3).transpose(1, 0, 2).astype(numpy.float64)
    middle = (a + b + c) / 3
    volumes = numpy.einsum('ij,ij->i', a, numpy.cross(b, c)) / 6
    volume = volumes.sum()
    areas = numpy.linalg.norm(numpy.cross(b - a, c - a), axis=1) / 2
    if abs(volume) < areas.sum() * 1e-4:
        return areas.sum() * 1e-4 + 1e-12, (middle * areas[:, None]).sum(axis=0) / max(areas.sum(), 1e-12)
    return abs(volume), (middle * 0.75 * volumes[:, None]).sum(axis=0) / volume


def _falling_over(items, objects, touching, changed, ground):
    """What stands on the floor with its weight beside its feet, such as a stool on three legs in one line."""
    near, front = set(), [i for i, item in enumerate(items) if item.owner in changed]
    near.update(front)
    while front:  # Only what hangs together with something that was changed.
        for j in touching[front.pop()]:
            if j not in near:
                near.add(j)
                front.append(j)
    near = {items[i].owner for i in near}
    found, seen = {}, set()
    for start, item in enumerate(items):
        if start in seen or item.owner not in near or not ground.carries(item) or not ground.level(item):
            continue
        group, front = {start}, [start]
        while front:
            for j in touching[front.pop()]:
                if j not in group:
                    group.add(j)
                    front.append(j)
        seen |= group
        owners = {items[i].owner for i in group}
        if not owners & changed or any(items[i].points is None for i in group) or \
                any(objects[name].get("aratasi_landmarks") or objects[name].get("aratasi_forms") or _grown(objects[name]) or objects[name].get("aratasi_rooted") or feedback.goes_along(objects[name]) or
                    any(m.type in _ADDS_SHAPE for m in objects[name].modifiers) for name in owners):
            continue
        weights = [_weight(objects[name]) for name in owners]
        centre = sum(volume * middle for volume, middle in weights)[:2] / sum(volume for volume, _middle in weights)
        points = numpy.concatenate([items[i].points for i in group])
        feet = points[points[:, 2] < points[:, 2].min() + item.fine * 1.5][:, :2]
        around = numpy.linspace(0, math.tau, 72, endpoint=False)
        ways = numpy.stack([numpy.cos(around), numpy.sin(around)])
        beside = ((centre @ ways) - (feet @ ways).max(axis=0)).max()
        height = points[:, 2].max() - points[:, 2].min()
        if beside > max(item.fine, 0.01 * height):
            names = [items[i].label for i in sorted(group)]
            found["tips", names[0]] = (
                "{:s} would fall over: the weight is above x {:.6g}, y {:.6g}, but what touches the floor reaches only from x {:.6g} to {:.6g} and "
                "from y {:.6g} to {:.6g}, {:.6g} m short of it. Put the feet around the weight, unless something else holds it.".format(
                    _listed(names), *centre, feet[:, 0].min(), feet[:, 0].max(), feet[:, 1].min(), feet[:, 1].max(), beside))
    return found


def _standing(names, state, changed):
    """Things that hang in the air, reach under the floor, sink into what is below, or stand where they should be carried."""
    objects = bpy.context.scene.objects
    items = _items(names, state, changed)
    ours = [i for i, item in enumerate(items) if item.owner in changed]
    if not ours or len(ours) * len(items) > _MOST:
        return {}
    found, ground = {}, _Ground()
    touching = _Touching([(item.low, item.high) for item in items])
    for item, fine in zip(items, touching.fine.tolist()):
        item.fine = fine
    how = " To move a piece, choose its points with select_mesh and use move_vertices." if any(i.piece for i in items) else ""

    # A flat thing at the bottom of three or more taller ones is a seat or a top left lying on the floor.
    lying = set()
    for i in sorted({i for one in ours for i in (one, *touching[one])}):
        flat = items[i]
        near = flat.fine + 0.02 * flat.size.z
        legs = [j for j in touching[i] if abs(items[j].low.z - flat.low.z) < near
                and items[j].size.z > flat.size.z * 2 and items[j].size.x < flat.size.x * 0.4 and items[j].size.y < flat.size.y * 0.4]
        # Legs are of one height and stand towards the corners. Houses and trees on their ground are neither under it nor a table.
        tops = sorted(items[j].high.z for j in legs)
        legs = [j for j in legs if items[j].high.z - tops[len(tops) // 2] < 0.03 * items[j].size.z + flat.fine > tops[len(tops) // 2] - items[j].high.z]
        if _GROUND.search(flat.owner) or not flat.size.z > 0 or not legs or any(
                max(items[j].high[k] for j in legs) - min(items[j].low[k] for j in legs) < 0.5 * flat.size[k] for k in (0, 1)):
            continue
        if len(legs) >= 3 and any(items[n].owner in changed for n in (i, *legs)):
            top = min(items[j].high.z for j in legs)
            lying.update([i, *legs])
            found["lies", flat.label] = (
                "{:s} lies at the feet of {:s}, with its bottom at z {:.6g}. If they carry it, as legs carry a seat or a table top, "
                "its bottom belongs at z {:.6g}: move it up by {:.6g}, and with it whatever stands on it.{:s}".format(
                    flat.label, _listed([items[j].label for j in legs]), flat.low.z, top, top - flat.low.z, how))

    for i in ours:
        item = items[i]
        if i in lying or feedback.goes_along(objects[item.owner]):
            continue
        (depth, floor), grown = ground.buried(item), _grown(objects[item.owner])
        rooted = ground.land is not None and objects[item.owner].get("aratasi_rooted")  # Posts are set into the ground.
        if depth > (item.size.z if grown or rooted else max(item.fine, 0.02 * item.size.z)) and item.size.z > 1e-4 * max(item.size):
            found["under", item.label] = "{:s} reaches {:s} under the {:s}. Move it up by {:.6g}, unless that is wanted.{:s}".format(
                item.label, _length(depth), "floor (z 0)" if ground.land is None else "ground, which is at z {:.6g} there".format(floor), depth, how)
            continue
        if grown or rooted:
            continue
        for j in touching[i]:
            other = items[j]
            # Pieces of one shape may run into each other: that is how they are held together.
            if j in lying or other.owner == item.owner:
                continue
            depth = other.high.z - item.low.z
            edge = item.fine * 0.05
            within = all(other.low[k] <= item.low[k] + edge and item.high[k] <= other.high[k] + edge for k in (0, 1))
            # Its bottom in the upper part of something: not a stick pushed deep into it, which may be meant. And only
            # where the top is flat: a head has to sink into its body a little.
            if within and other.low.z + item.fine / 2 < item.low.z and max(item.fine * 1.5, 0.03 * item.size.z) < depth < item.size.z * 0.5 \
                    and other.flat_top(item.low, item.high):
                found["sunk", item.label] = (
                    "{:s} is sunk {:s} into {:s}, whose top is z {:.6g}. If it stands on it, move it up by {:.6g}.{:s}".format(
                        item.label, _length(depth), other.label, other.high.z, depth, how if item.piece else ""))
                break

    found.update(_falling_over(items, objects, touching, changed, ground))

    def held(i):
        """Whatever hangs together with the floor, or with something that was there before, is held."""
        item = items[i]
        return ground.carries(item) or bool(objects[item.owner].get("aratasi_hangs")) or item.owner not in changed or feedback.carried(objects[item.owner])

    seen = set()
    for start in ours:
        if start in seen or held(start):
            continue
        group, front, hangs = {start}, [start], True
        while front:
            for j in touching[front.pop()]:
                if held(j):
                    hangs = False
                elif j not in group:
                    group.add(j)
                    front.append(j)
        seen |= group
        if not hangs:
            continue
        own_names = [items[i].label for i in sorted(group)]
        folder = repeating.set_out(objects[items[start].owner])
        text = "{:s} {:s} in the air, touching nothing: the lowest point is z {:.6g}".format(
            _listed(own_names), "hangs" if len(group) == 1 else "hang", min(items[i].low.z for i in group))
        if len(group) < len(items):
            nearest, own, away = 0, start, math.inf
            for i in sorted(group)[:200]:
                gaps = touching.gaps(i)
                gaps[list(group)] = math.inf
                if folder is not None:  # The next one of its kind does not hold it either.
                    gaps[[j for j, one in enumerate(items) if one.owner in folder.objects]] = math.inf
                if gaps.min() < away:
                    nearest, own, away = int(gaps.argmin()), i, gaps.min()
            a, b = items[own], items[nearest]
            steps = []
            for k, axis in enumerate("xyz"):
                if b.low[k] > a.high[k]:
                    steps.append("{:+.6g} in {:s}".format(b.low[k] - a.high[k], axis))
                elif a.low[k] > b.high[k]:
                    steps.append("{:+.6g} in {:s}".format(b.high[k] - a.low[k], axis))
            if folder is not None and len(folder.objects) > 1:
                text += ". The nearest thing is {:s}, {:.6g} m away".format(b.label, away) if away < math.inf else ""
            elif away < math.inf:
                text += ". The nearest thing is {:s}; moving by {:s} would make them touch".format(b.label, " and ".join(steps))
        if ground.land is not None:
            lowest = min((items[i] for i in group), key=lambda item: item.low.z)
            below = ground.under(lowest)[1]
            if 0 < lowest.low.z - below < max(lowest.size):
                text += ". The ground under it is at z {:.6g}: move it down by {:.6g} to stand there".format(below, lowest.low.z - below)
        found["air", own_names[0]] = text + ". Put right what should be held up, unless it is meant to float.{:s}".format(
            how if any(items[i].piece for i in group) else "")
    return found


def _amount(match):
    """``(metres or None, factor or None)`` of a number with its unit."""
    number, unit = float(match["number"].replace(",", ".")), match["unit"].lower()
    if unit in {"%", "percent"}:
        return None, number / 100
    return number * next(metres for begins, metres in _UNITS if unit.startswith(begins)), None


def _sides(how, item):
    """Which measures of a thing a word like 'thicker' can mean, as (name, how to read it)."""
    own = [("width", lambda s: s["own"][0]), ("depth", lambda s: s["own"][1]), ("height", lambda s: s["own"][2])]
    order = sorted(range(3), key=lambda i: item["own"][i])
    if how.startswith(("thick", "thin")):  # A rod has two thin sides.
        return [own[i] for i in order[:2] if item["own"][i] <= item["own"][order[0]] * 1.5]
    if how.startswith(("wide", "narrow", "across", "in diameter")):
        return own[:2] + [("width in x", lambda s: s["size"][0]), ("width in y", lambda s: s["size"][1])]
    if how.startswith(("tall", "high", "low")):
        return [("height", lambda s: s["size"][2]), ("top", lambda s: s["high"].z), ("bottom", lambda s: s["low"].z), own[2]]
    if how.startswith(("long", "short")):
        return [own[order[2]], ("height", lambda s: s["size"][2])]
    return own


_WIDE = re.compile(r"(\d+(?:\.\d+)?(?:e-?\d+)?) m (?:wide|high|long)\b")


def _said_and_measured(request, before, now, new, altered, made_wide=()):
    """The numbers of the request beside what was measured. Only what can be told from whole things."""
    found = {}
    whole = [n for n in altered if before[n]["mark"] == now[n]["mark"] and not (before[n]["led"] and now[n]["led"])]
    if whole and len(whole) == len(altered):  # Reshaping a part does not show in the size of the thing.
        for match in (m for pattern in _BY_MORE for m in pattern.finditer(request)):
            how, (metres, factor) = match["how"].lower(), _amount(match)
            sign = _MORE[how]

            def fits(name, read):
                old, new_value = read(before[name]), read(now[name])
                goal = sign * (metres if metres is not None else factor * old)
                return abs(new_value - old - goal) <= abs(goal) * 0.03 + touch(abs(goal), 1e-4)
            if not any(fits(n, read) for n in whole for _side, read in _sides(how, before[n])):
                found["said", match[0].lower()] = "The request says \"{:s}\", but nothing changed like that. Measured: {:s}. Which side is " \
                    "meant by \"{:s}\"? {:s}. Undo the wrong change.".format(
                        one_line(match[0]), "; ".join("{:s} size {!s} -> {!s}".format(
                            one_line(n), rounded(before[n]["own"]), rounded(now[n]["own"])) for n in whole[:4]), how,
                        "; ".join("of {:s} its {:s}".format(one_line(n), " or ".join(dict.fromkeys(
                            side for side, _read in _sides(how, before[n])))) for n in whole[:4]))
        for match in _THIS_FAR.finditer(request):
            metres, _factor = _amount(match)
            if metres is None or match["number"] in "".join(m[0] for p in _BY_MORE for m in p.finditer(request)):
                continue
            steps = {n: (now[n]["low"] + now[n]["high"] - before[n]["low"] - before[n]["high"]) / 2 for n in whole}
            near = metres * 0.03 + touch(metres, 1e-4)
            if not any(abs(v - metres) <= near for step in steps.values() for v in (step.length, *map(abs, step))):
                found["said", match[0].lower()] = "The request says \"{:s}\". Measured: {:s}.".format(one_line(match[0]), "; ".join(
                    "{:s} moved by {!s}".format(one_line(n), rounded(step)) for n, step in list(steps.items())[:4]))
        for match in _THIS_TURN.finditer(request):
            goal = math.radians(float(match["number"].replace(",", ".")) % 360)
            goal = min(goal, math.tau - goal)
            turns = {}
            for n in whole:
                angle = before[n]["turn"].rotation_difference(now[n]["turn"]).angle
                turns[n] = min(angle, math.tau - angle)
            if not any(abs(angle - goal) < 0.01 for angle in turns.values()):
                found["said", match[0].lower()] = "The request says \"{:s}\". Measured: {:s}.".format(one_line(match[0]), "; ".join(
                    "{:s} turned by {:.6g} degrees".format(one_line(n), math.degrees(angle)) for n, angle in list(turns.items())[:4]))
    made = [n for n in new + altered if now[n]["type"] in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}]
    if made:
        low = Vector([min(now[n]["low"][i] for n in made) for i in range(3)])
        high = Vector([max(now[n]["high"][i] for n in made) for i in range(3)])
        together = {"low": low, "high": high, "size": high - low, "own": high - low}
        for match in _THIS_BIG.finditer(request):
            metres, _factor = _amount(match)
            how = match["how"].lower()
            near = (metres or 0) * 0.03 + touch(metres or 0, 1e-4)
            if metres is None or any(abs(wide - metres) <= near for wide in made_wide) or any(
                    abs(read(item) - metres) <= near for item in (together, *(now[n] for n in made))
                    for _side, read in _sides(how, item)):
                continue
            found["said", match[0].lower()] = "The request says \"{:s}\", but nothing measures that. Measured: all together {!s}; {:s}{:s}.".format(
                one_line(match[0]), rounded(together["size"]), "; ".join(
                    "{:s} {!s}".format(one_line(n), rounded(now[n]["own"])) for n in made[:8]),
                "; strokes and holes were " + ", ".join("{:.6g}".format(wide) for wide in sorted(made_wide)[:8]) + " wide" if made_wide else "")
        found.update(_said_open(request, now, made, made_wide))
    return found


def _said_open(request, now, made, made_wide):
    """An inside diameter in the request, beside the holes of what was made."""
    found = {}
    for match in (m for pattern in _THIS_OPEN for m in pattern.finditer(request)):
        metres, _factor = _amount(match)
        if not metres or any(abs(wide - metres) <= metres * 0.03 for wide in made_wide):
            continue
        different = {bpy.context.scene.objects[n].data: n for n in reversed(made)}  # Of many copies one is enough.
        holes = {n: precision.hole(bpy.context.scene.objects[n]) for n in reversed(different.values())}
        holes = {n: wide for n, wide in holes.items() if wide}
        if not any(abs(wide - metres) <= metres * 0.015 for wide in holes.values()):
            found["said", match[0].lower()] = (
                "The request says \"{:s}\", but no hole measures that. Measured: {:s}. Make the ring or tube again with add_object and hole {:.6g}, "
                "and with a size that is wider than that; then set what belongs on it to its new size.".format(
                    one_line(match[0]), "; ".join("the hole in {:s} is {:.6g} m wide".format(one_line(n), wide) for n, wide in list(holes.items())[:6])
                    or "nothing has a hole through its middle", metres))
    return found


def _together(found):
    """What is wrong with many copies in the same way is one thing to put right, and never one copy at a time."""
    sets = {}
    for key in found:
        obj = bpy.context.scene.objects.get(key[1]) if len(key) == 2 and key[0] in _OF_ONE else None
        folder = repeating.set_out(obj) if obj is not None else None
        if folder is not None:
            sets.setdefault((key[0], folder.name), []).append(key)
    for (_kind, name), keys in sets.items():
        if len(keys) < 2:
            continue
        # How far to move the one is no help: all of them belong somewhere else.
        said = re.sub(r" (?:If it stands on it, m|M)ove it .*?\.(?= |$)", "", found[keys[0]])
        text = "{:s} The same is true of {:d} more of the {:d} in {:s}. They were set out together, so do not move them one by one: {:s}. Or correct " \
            "what they belong to, if that is what is wrong.".format(
                said, len(keys) - 1, len(bpy.data.collections[name].objects), one_line(name), repeating.again(bpy.data.collections[name]))
        found = {key: text if key == keys[0] else kept for key, kept in found.items() if key == keys[0] or key not in keys}
    return found


def _lost_footing(before, now, altered, request):
    """What stood on something, was changed or left behind, and does not stand on it any more."""
    found = {}
    moving = re.search(r"\b(move|lift|raise|up|higher|lower|away|put|place|on|off)\b", request, re.I)
    for name, other, gap in feedback.lost_footing(before, now, altered):
        if moving and name in altered and (before[name]["own"] - now[name]["own"]).length < touch(max(before[name]["size"]), 1e-4) and other not in altered:
            continue  # It was only moved, which is what was asked for.
        found["footing", name] = "{:s} stood on {:s}. Now its bottom is {:.6g} m {:s} it. Move it by {:+.6g} in z, unless it is meant to be " \
            "so.".format(one_line(name), one_line(other), abs(gap), "above" if gap > 0 else "below the top of", -gap)
    return found


def _too_far(state, changed):
    """Small things so far out that their numbers are too coarse for them: they shake and lose their form."""
    found = {}
    for name in changed:
        item = state[name]
        size, away = max(item["own"]), max(map(abs, (*item["low"], *item["high"])))
        exact = away * 1.2e-7
        if size > 0 and exact > size * 0.005:
            found["far", name] = (
                "{:s} is {:.6g} m away from the middle of the scene. Numbers that large are only exact to {:.2g} m, which is too coarse for "
                "something {:.6g} m big. Put fine work near the middle.".format(one_line(name), away, exact, size))
    return dict(list(found.items())[:4])


def _doubled(state, changed):
    """The same thing made twice in one place."""
    seen, found = {}, {}
    objects = bpy.context.scene.objects
    for name in state:
        if objects[name].type != 'MESH' or state[name]["size"].length < 1e-9:
            continue
        step = 10.0 ** math.floor(math.log10(touch(max(state[name]["size"]), 1e-4)))
        key = tuple(round(v / step) for v in (*state[name]["low"], *state[name]["high"])) + (len(objects[name].data.vertices),)
        if key in seen and (name in changed or seen[key] in changed):
            found["twice", name] = ("{:s} and {:s} are in the same place and have the same size. Remove one if it was made twice.".format(
                one_line(seen[key]), one_line(name)))
        seen.setdefault(key, name)
    found.update(_made_again(state, changed, found))
    return found


def _made_again(state, changed, known):
    """Things of the same size that lie in each other: a second attempt whose first one was left behind."""
    objects = bpy.context.scene.objects
    names = [n for n in state if objects[n].type == 'MESH' and copies.TAG not in objects[n] and min(state[n]["own"]) > 0]
    tree = KDTree(len(names))
    middles = [(state[n]["low"] + state[n]["high"]) / 2 for n in names]
    for i, middle in enumerate(middles):
        tree.insert(middle, i)
    tree.balance()
    pairs, done = {}, {name for key in known for name in key[1:]}
    for i, name in enumerate(names):
        if name not in changed or name in done:
            continue
        own, folder = state[name]["own"], repeating.set_out(objects[name])
        for middle, j, away in tree.find_n(middles[i], 6):
            other = names[j]
            if j == i or away > min(own) * 0.5 or (state[other]["own"] - own).length > max(own) * 0.01 or {name, other} & done:
                continue
            if folder is not None and folder == repeating.set_out(objects[other]):
                continue  # Set out closely on purpose, such as blades of grass.
            turn = objects[name].matrix_world.to_quaternion().rotation_difference(objects[other].matrix_world.to_quaternion())
            if min(turn.angle, 2 * math.pi - turn.angle) > 0.05 and max(own) > min(own) * 1.02:
                continue  # Two bars that cross.
            done |= {name, other}
            pairs.setdefault(tuple(sorted((_sort_of(name), _sort_of(other)))), []).append((name, other))
            break
    found = {}
    for (one, two), both in pairs.items():
        groups = {}
        for name in (n for pair in both for n in pair):
            groups.setdefault(_sort_of(name), []).append(name)
        parts = desk.now().plan.parts if desk.now().plan is not None else {}
        # Of two attempts the planned one stays, or else the one that has its material, or the first.
        order = sorted(groups, key=lambda k: (not any(n in parts for n in groups[k]), not any(objects[n].material_slots for n in groups[k]), names.index(groups[k][0])))
        spare = groups[order[-1]] if len(order) > 1 else [pair[1] for pair in both]
        folder = repeating.set_out(objects[spare[0]])
        if folder is not None and len(spare) >= len(folder.objects):
            first = str(folder[FIRST]).split("\n")  # The name of the collection stands for the copies, not for these.
            spare = [n for n in spare if n in first or repeating.set_out(objects[n]) != folder] + [folder.name]
        a, b = both[0]
        found["again", a] = "{:s} and {:s} have the same size and lie in each other{:s}. If they were made twice, remove one of each: delete_objects with " \
            "names {:s}.".format(one_line(a), one_line(b), "" if len(both) == 1 else ", and so do {:d} more pairs like them".format(len(both) - 1),
                                 json.dumps([one_line(n) for n in spare[:200]], ensure_ascii=False))
    return found


def _sort_of(name):
    """What ``name`` is one of: "Stone.004" and "Stone_12" are stones."""
    return re.sub(r"[ ._-]*\d+$", "", name) or name


def _clear(obj):
    """Whether one can look into it, as with glass."""
    for slot in obj.material_slots:
        for node in slot.material.node_tree.nodes if slot.material is not None and slot.material.node_tree else ():
            if node.type in {'BSDF_GLASS', 'BSDF_TRANSPARENT', 'BSDF_REFRACTION', 'BSDF_TRANSLUCENT'}:
                return True
            if node.type == 'BSDF_PRINCIPLED':
                through, solid = node.inputs["Transmission Weight"], node.inputs["Alpha"]
                if through.is_linked or solid.is_linked or through.default_value > 0.01 or solid.default_value < 0.99:
                    return True
    return False


def _is_inside(tree, points, size):
    """Whether all ``points`` are in the solid part of a closed surface: a ray from there comes out an odd number of times."""
    for way in (Vector((0.0123, 0.0317, 1.0)).normalized(), Vector((1.0, 0.0271, 0.0149)).normalized()):
        for point in points:
            at, times = Vector(point), 0
            while times < 64:
                hit = tree.ray_cast(at, way)[0]
                if hit is None:
                    break
                at, times = hit + way * size * 1e-5, times + 1
            if times % 2 == 0:
                return False
    return True


def _closed_in(tree, middle, reach):
    """Whether nothing can be seen from outside of what is at ``middle``: whichever way one looks from there, there is a wall."""
    for i in range(60):  # Evenly in all directions.
        z = 1 - (2 * i + 1) / 60
        flat, turn = math.sqrt(1 - z * z), i * 2.399963
        if tree.ray_cast(middle, Vector((flat * math.cos(turn), flat * math.sin(turn), z)), reach)[0] is None:
            return False
    return True


def _hidden(names, state, changed):
    """Things that are wholly inside another closed one, where nobody will ever see them, such as glass in a solid frame."""
    objects, camera = bpy.context.scene.objects, bpy.context.scene.camera
    # Clothes lie close round a figure, which the measure for "inside" takes for being in it.
    things = [n for n in names if objects[n].type == 'MESH' and copies.TAG not in objects[n] and objects[n].data.polygons and wardrobe.TAG not in objects[n]]
    if len(things) < 2:
        return {}
    low, high = (numpy.array([tuple(state[n][side]) for n in things]) for side in ("low", "high"))
    trees, within = {}, {}
    graph = bpy.context.evaluated_depsgraph_get()
    for i, name in enumerate(things):
        around = ((low <= low[i]) & (high >= high[i])).all(axis=1) & ((high - low).sum(axis=1) > (high[i] - low[i]).sum())
        for j in numpy.nonzero(around)[0][:20].tolist():
            outer = objects[things[j]]
            folder = repeating.set_out(outer)
            if folder is not None and any(first != outer.name and first in objects and objects[first].data == outer.data
                                          for first in str(folder[FIRST]).split("\n")):
                continue  # The first one of its copies stands for all of them.
            if not (name in changed or outer.name in changed) or len(outer.data.polygons) > _BIG_MESH * 4:
                continue
            if outer.name not in trees:
                eye = camera.matrix_world.translation if camera is not None else None
                seen_from_within = eye is not None and all(low[j][k] < eye[k] < high[j][k] for k in range(3))
                trees[outer.name] = None if _clear(outer) or seen_from_within else BVHTree.FromObject(outer, graph)
            tree = trees[outer.name]
            if tree is None or abs(outer.matrix_world.determinant()) < 1e-30:
                continue
            points = _points(objects[name])
            points = points[::max(len(points) // 40, 1)]
            faces = objects[name].data.polygons
            if len(faces) <= 2000:  # The corners of a pane may be let into its frame. What is seen is the middle of it.
                centres = numpy.empty(len(faces) * 3, numpy.float32)
                faces.foreach_get("center", centres)
                own = numpy.array(objects[name].matrix_world, numpy.float64)
                points = numpy.concatenate([points, (centres.reshape(-1, 3) @ own[:3, :3].T + own[:3, 3])[::max(len(faces) // 40, 1)]])
            middle = (points.min(axis=0) + points.max(axis=0)) / 2
            points = middle + (points - middle) * 0.97  # What only touches the walls of an opening is in the opening.
            back = numpy.array(outer.matrix_world.inverted(), numpy.float64)
            points = points @ back[:3, :3].T + back[:3, 3]
            reach = max(outer.dimensions) / max(max(map(abs, outer.matrix_world.to_scale())), 1e-12)
            # In a hollow that it nearly fills, such as a pane in a box, and not a table in a room.
            fills = sorted((high[i] - low[i]) / numpy.maximum(high[j] - low[j], 1e-12))[1] > 0.6
            if _is_inside(tree, points, reach) or fills and _closed_in(tree, Vector(points.mean(axis=0)), reach * 4):
                within.setdefault(outer.name, []).append(name)
                break
    found = {}
    for outer, inner in list(within.items())[:6]:
        it = "it" if len(inner) == 1 else "them"
        # The way through is where the thing inside is thinnest, and a frame is left around it.
        size, room = state[inner[0]]["high"] - state[inner[0]]["low"], state[outer]["high"] - state[outer]["low"]
        through = min(range(3), key=lambda k: size[k])
        opening = [room[k] * 3 if k == through else min(size[k], room[k] * 0.88) for k in range(3)]
        number = len(alike(objects[outer], {}))
        found["hidden", outer] = (
            "{:s} {:s} wholly inside {:s}, which is closed all round, so nobody can see {:s}. If {:s} belongs in an opening, make that first: add_object CUBE, "
            "name Opening, size {!s}, location {!s}; then combine with name {:s}, other Opening and how CUT{:s}. Otherwise move {:s} out, or say that {:s} meant "
            "to be hidden.".format(
                _listed(inner), "is" if len(inner) == 1 else "are", one_line(outer), it, it, rounded(opening),
                rounded((state[inner[0]]["high"] + state[inner[0]]["low"]) / 2), one_line(outer),
                ", which opens its {:d} copies too".format(number) if number else "", it, "it is" if len(inner) == 1 else "they are"))
    return found


def _lying(names, state):
    """Windows and doors that lie flat, because their height was given as their depth."""
    found = {}
    for name in names:
        obj = bpy.context.scene.objects[name]
        upright = plan.lying(name, state[name]["size"]) if obj.type == 'MESH' and copies.TAG not in obj else None
        folder = repeating.set_out(obj) if upright else None
        if not upright or folder is not None and name not in str(folder[FIRST]).split("\n"):
            continue
        found["flat", name] = "{:s} lies flat: it is {:.6g} m deep and only {:.6g} m high. If it belongs in a wall, set its size to {!s} with " \
            "update_object{:s}.".format(one_line(name), state[name]["size"][1], state[name]["size"][2], rounded(upright),
                                        ", and then " + repeating.again(folder) if folder is not None else "")
    return dict(list(found.items())[:4])


def _broken(names):
    """Meshes with faults that show, or that a printer or a later step trips over."""
    found = {}
    for name in names:
        obj = bpy.context.scene.objects[name]
        if obj.type != 'MESH' or not len(obj.data.vertices):
            continue
        state = meshes.counted(obj)
        loose, flat, inward = state["loose"] if state["faces"] else 0, state["flat"], state["inward"]
        if inward:
            found["inward", name] = ("{:s} is inside out: its faces point inwards. mesh.normals_make_consistent in EDIT mode, with everything "
                         "selected, puts that right.".format(one_line(name)))
        if loose:
            found["loose", name] = ("{:s} has {:d} loose points that belong to no face. run_command with command mesh.delete_loose and object {:s} removes them.".format(
                one_line(name), loose, one_line(name)))
        if flat:
            found["flat", name] = ("{:s} has {:d} faces with no area. run_command with command mesh.dissolve_degenerate and object {:s} removes them.".format(
                one_line(name), flat, one_line(name)))
    return found


@contextlib.contextmanager
def _frame_kept():
    scene = bpy.context.scene
    frame = scene.frame_current
    try:
        yield
    finally:
        scene.frame_set(frame)


def _something_moves():
    scene = bpy.context.scene
    return bool(scene.rigidbody_world) or bool(effects.known()) or any(
        data.animation_data and (data.animation_data.action or data.animation_data.drivers or data.animation_data.nla_tracks)
        for obj in scene.objects for data in (obj, obj.data, getattr(obj.data, "shape_keys", None))
        if data is not None and hasattr(data, "animation_data"))


# -----------------------------------------------------------------------------
# What the model is told about its work

def _posture(size):
    """How a shape stands, which numbers do not show to a small model."""
    x, y, z = size
    if z < 0.25 * min(x, y):
        return "flat, lying"
    if min(x, y) < 0.25 * max(x, y) and min(x, y) < 0.25 * z:
        return "a thin upright board, wide in " + ("x" if x > y else "y")
    if z > 3 * max(x, y):
        return "tall and thin"
    if max(x, y) > 3 * z:
        return "long and low, along " + ("x" if x > y else "y")
    return "about as wide as it is high" if 0.6 < z / max(x, y, 1e-9) < 1.6 else ""


def _unmeasured(shaped):
    """A 3D model was attached to work after, and nobody ever looked how far the work is from it."""
    models = [one_line(os.path.basename(path)) for path in attach.all_of() if project.kind_of(path) == 'MODEL']
    if not shaped or not models or any(originals.was_used(title) for title in models):
        return {}
    return {("reference", models[-1]): "The person attached the 3D model {:s} to work after, but the work was never measured against it. Use compare_model, put right what it finds, or say why the model does "
                                       "not matter here.".format(models[-1])}


def _asked_away(request):
    """The places of a face whose lines the request wants gone."""
    if not _TAKE_AWAY.search(request):
        return ()
    found = []
    for pattern, places in _LINES:
        if re.search(pattern, request, re.I):
            # "Wrinkles" alone means all of them; with a place that was named, only those.
            if pattern == r"wrinkles?" and found:
                continue
            found += [place for place in places if place not in found]
    return tuple(found)


def _creased(figure, place):
    """``(how deep the lines drawn there are, how uneven the shape is there)``, in metres."""
    # The line itself, not all of the broader strip that is marked to take it away: that one's edge shifts when the skin is healed.
    chosen, _width = pointing.named_place(figure, place, 0.009 * figure.get("aratasi_scale", 1.0) if place == 'NOSE_FOLDS' else None)
    if chosen.sum() < 8:
        return 0.0, 0.0
    drawn = 0.0
    mesh = figure.data
    lines = mesh.attributes.get(folds.NAME)
    skinned = any(slot.material is not None and details._SKIN in slot.material for slot in figure.material_slots)
    if lines is not None and skinned and len(lines.data) == len(mesh.vertices):
        table = numpy.empty(len(mesh.vertices) * 3, numpy.float32)
        lines.data.foreach_get("vector", table)
        deep = table.reshape(-1, 3)[:, 1]
        soft = mesh.attributes.get(healing._SOFTEN)
        if soft is not None and len(soft.data) == len(mesh.vertices):
            taken = numpy.empty(len(mesh.vertices), numpy.float32)
            soft.data.foreach_get("value", taken)
            deep = deep * (1 - numpy.clip(taken, 0, 1))
        drawn = float(numpy.percentile(deep[chosen], 98))
    return drawn, healing.unevenness(figure, chosen)[1]


def _figures_meant(request):
    figures = [o for o in bpy.context.scene.objects if wardrobe.is_figure(o) and not o.hide_render]
    named = [o for o in figures if o.name.lower() in request.lower()]
    return named or (figures if len(figures) == 1 else [])


class Check:
    """Follows one request, from its first change to the end."""

    def __init__(self, request):
        self.request = request
        if not desk.now().busy:
            desk.now().clear()
        self.before = None  # The scene as the request found it, once something is about to change.
        self.calls = ""  # Everything that was asked of the tools, to see which things were meant.
        self.failed = {}  # (tool, thing) -> what went wrong and was not done since.
        self.rounds = self.reviews = 0
        self.changes = 0
        self._reviewed_at = -1
        self._issues = set()  # Health problems the scene had already.
        self._told = {}  # What the tests found before, as it was said. Said again only if it is not the same any more.
        self._ever = set()
        self._pushed = False
        self._script = False
        self.cutters = set()  # What was kept after it had cut a shape out of another.
        self.wide = set()  # Widths of what is no object: strokes of paint, lines, holes.
        self.trades = None  # The specialists who have not looked at it yet, once it is their turn.
        self._followed = []  # Sounds that were made again because what they belong to had changed.
        self.refused = False  # The person said no to a step, so nothing is asked for again.
        self._lines = {}  # (figure, place) -> how deep the lines were there, for a request to take them away.

    def starts(self):
        """Before the first change."""
        if self.before is None:
            self.before = feedback.snapshot()
            doctor.scan(bpy.context)
            self._issues = {issue.key for issue in doctor.issues}
            # How the lines that are to go are now, to see at the end whether they went.
            self._lines = {(figure.name, place): _creased(figure, place)
                           for figure in _figures_meant(self.request) for place in _asked_away(self.request)}

    def saw(self, name, arguments, text, failed, *, changes):
        """After each step."""
        if not changes:
            return
        arguments = arguments if isinstance(arguments, dict) else {}
        about = str(arguments.get("name") or arguments.get("object") or arguments.get("names") or "")
        if failed:
            self.failed[name, about] = one_line(text.splitlines()[-1] if text else "it did not work")[:300]
            return
        self.changes += 1
        self._script = self._script or name == "run_python"
        if name == "combine" and arguments.get("keep"):
            self.cutters.add(str(arguments.get("other")))
        if name in {"paint", "draw", "combine"}:
            self.wide.update(float(number) for number in _WIDE.findall(text))
        self.calls += json.dumps(arguments, ensure_ascii=False, default=str) + "\n"
        if name == "film":
            self.calls += "\n".join(m.name for m in bpy.context.scene.timeline_markers) + "\n"
        if name == "set_camera" and bpy.context.scene.camera is not None:
            self.calls += bpy.context.scene.camera.name + "\n"  # It is asked for without its name.
        for key in [key for key in self.failed if key[0] == name or (about and key[1] == about)]:
            del self.failed[key]

    # What changed.

    def _compare(self):
        now = feedback.snapshot()
        before = self.before or {}
        others = desk.now().others
        new = [n for n in now if n not in before and n not in others]
        altered = [n for n in now if n in before and n not in others and (
            feedback.moved(before[n], now[n]) or any(before[n][k] != now[n][k] for k in ("mark", "poses", "materials", "modifiers")))]
        gone = [n for n in before if n not in now and n not in others]
        return now, new, altered, gone

    def _meant(self, name):
        """Whether a step or the request named ``name``, or something it belongs to."""
        obj = bpy.context.scene.objects.get(name)
        if obj is not None and (repeating.set_out(obj) is not None and re.sub(r"\.\d{3,}$", "", name) in self.calls or
                                any(shown[0].name in self.calls for shown in copies.sources(obj))):
            return True  # Copies go along with the first of them.
        while obj is not None:
            if obj.name in self.calls or obj.name.lower() in self.request.lower():
                return True
            obj = obj.parent
        return name in self.calls or name.lower() in self.request.lower()

    def _unasked(self, now, altered):
        found = {}
        if self._script:
            return found  # What a script meant to change cannot be told from its text.
        for name in altered:
            old, new = self.before[name], now[name]
            if self._meant(name) or feedback.goes_along(bpy.context.scene.objects[name]):
                continue
            if feedback.moved(old, new):
                found["unasked", name] = ("{:s} was moved or resized although no step named it: its centre was {!s} and is {!s}, its size was {!s} "
                             "and is {!s}. Put it back unless that was asked for.".format(
                                 one_line(name), *(rounded(one) for one in (
                                     (old["low"] + old["high"]) / 2, (new["low"] + new["high"]) / 2, old["size"], new["size"]))))
            elif old["mark"] != new["mark"]:
                found["unasked", name] = ("The shape of {:s} changed although no step named it. Undo that unless it was asked for.".format(
                    one_line(name)))
        return dict(list(found.items())[:8])

    def _too_much(self, now, altered):
        if not _SMALL.search(self.request):
            return {}
        found = {}
        for name in altered:
            old, new = self.before[name], now[name]
            for i, axis in enumerate("xyz"):
                if old["size"][i] > 1e-7 and not 0.65 < new["size"][i] / old["size"][i] < 1.5:
                    found["much", name] = ("The request asks for a small change, but the {:s} size of {:s} went from {:.6g} to {:.6g}. "
                                 "About 5 to 10 percent is a small change.".format(
                                     axis, one_line(name), old["size"][i], new["size"][i]))
        return found

    def _bare(self, now, new, altered):
        """Things that were left without a material among others that have one, so that they stay plain grey."""
        if _ONLY_FORM.search(self.request):
            return {}
        objects, parts = bpy.context.scene.objects, desk.now().plan.parts if desk.now().plan is not None else {}
        bare, half, dressed, lost = [], [], 0, False
        for name in new + altered:
            obj = objects[name]
            if not _shows(obj) or obj.hide_render or obj.is_holdout or obj.is_shadow_catcher or name in self.cutters or _NOT_SHOWN.search(name):
                continue
            had = bool(self.before[name]["materials"]) if name in altered else None
            open_ = _without_material(obj) if had is not False else None  # Else it was like that before.
            if open_ is None:
                continue
            if open_ > 0.999:
                bare.append(name)
                lost = lost or bool(had)
            elif open_ > 0.005:
                half.append((name, open_))
            else:
                dressed += 1
        planned = [n for n in bare if n in parts and parts[n].material]
        found = {}
        if bare and (dressed or planned or lost or len(bare) > 2 or _LOOKS.search(self.request)):
            found["bare", ""] = "No material on {:s}, so {:s} plain grey in the picture{:s}. Use {:s}, or say why {:s} to stay like that.".format(
                _listed([one_line(n) for n in bare], 8), "it is" if len(bare) == 1 else "they are",
                "; your plan says " + ", ".join("{:s} for {:s}".format(one_line(parts[n].material), one_line(n)) for n in planned[:4]) if planned else "",
                " and ".join(word for word, meant in (("add_skin for the figure", True), ("set_material or a texture", False)) if any(("aratasi_kind" in objects[n]) == meant for n in bare)),
                "it is" if len(bare) == 1 else "they are")
        for name, open_ in half[:4]:
            found["bare", name] = "{:.0f} % of the surface of {:s} has no material and is plain grey, while the rest has one. Give those faces one too.".format(max(100 * open_, 1), one_line(name))
        return found

    def _unreal(self, new):
        """What gives new things away as made by a computer, if they are to look real."""
        if style.of(self.request) != 'REALISTIC' or experts._PLAIN.search(self.request) or experts._COPIED.search(self.request):
            return {}
        objects = bpy.context.scene.objects
        names = [n for n in new if _shows(objects[n]) and not objects[n].hide_render and not objects[n].is_holdout and not objects[n].is_shadow_catcher
                 and n not in self.cutters and not _NOT_SHOWN.search(n)]
        return realism.faults(names, surfaces=not _ONLY_FORM.search(self.request))

    def _heard(self):
        """What is wrong with what is heard, and what was asked for but is not heard."""
        known, others = mixing.ours(), mixing.others()
        found = {}
        if not _NOT_HEARD.search(self.request):
            for word, role, pattern in _TO_HEAR:
                if pattern.search(self.request) and not others and not any(how["role"] == role or not role for _strip, how in known):
                    found["silent", word] = "The request seems to ask for {:s}, but the film has none. Use {:s}, unless it means something else.".format(
                        word, {"music": "add_music", "speech": "speak"}.get(word, "add_sound"))
        if not known:
            return found
        figures = [o.name for o in skeleton.people() if not o.hide_render]
        nobody = [how for _strip, how in known if how["role"] == 'SPEECH' and not how.get("who") and not how.get("speaker")]
        if figures and nobody and _SAYS.search(self.request) and not _NARRATED.search(self.request):
            found["sound", "nobody"] = ("Somebody is to say {!r}, but no mouth moves with it: it is a voice from nowhere. Call speak again with the same text and name, one of {:s}. "
                                        "It takes the place of this.".format(one_line(nobody[0].get("text", ""))[:60], _listed([one_line(n) for n in figures])))
        rate, talk = mixing.rate(), []
        for strip, how in known:
            who = how.get("who")
            if who and who not in bpy.context.scene.objects:
                found["sound", strip.name] = "The sound {:s} comes from {:s}, which is not in the scene any more. Take it away with remove, or make it again.".format(
                    one_line(strip.name), one_line(who))
            if how["role"] == 'SPEECH':
                talk.append((how["first"], how["first"] + how["seconds"] * rate, strip.name))
        for (_a, until, one), (begins, _b, other) in zip(talk, talk[1:]):
            if until - begins > 0.25 * rate:
                found["sound", other] = "{:s} and {:s} are said at the same time for {:.2g} s. Give the second first_frame {:d}, unless they are meant to talk at once.".format(
                    one_line(one), one_line(other), (until - begins) / rate, round(until + 0.3 * rate))
        facts = mixing.measure()
        if facts["above"] is not None and facts["above"] < 7:
            found["sound", ""] = "Speech stands only {:.0f} dB above the other sounds, which is hard to understand. Give the others less volume.".format(facts["above"])
        elif facts["peak"] > -0.3:
            found["sound", ""] = "The sound is too loud at its peak ({:.1f} dB) and will crackle. Give the loudest sounds less volume.".format(facts["peak"])
        return found

    def _faces(self, new, altered):
        """Somebody whose words or expressions are all filmed from behind."""
        scene, found = bpy.context.scene, {}
        if scene.camera is None:
            return found
        rate, at = mixing.rate(), {}
        for _strip, how in mixing.ours():
            if how["role"] == 'SPEECH' and how.get("who"):
                at.setdefault(how["who"], []).append(how["first"] + how["seconds"] * rate / 2)
        people = skeleton.people()
        if set(new + altered) and not filming.shots():
            for figure in [o for o in people if not o.hide_render][:6]:
                better = filming.cut_head(figure)
                if better is not None:
                    found["film", figure.name + " cut"] = (
                        "The edge of the picture cuts off the top of the head of {:s}. set_camera with look_at {!s} and lens {:.0f} shows all of it, with a little room above, unless it is meant "
                        "to be cut.".format(one_line(figure.name), rounded(better[0]), better[1]))
        for figure in people:
            rig = skeleton.of(figure)
            kept = json.loads(rig[face.TAG]) if rig is not None and face.TAG in rig else None
            if kept and kept["faces"]:
                at.setdefault(figure.name, []).extend(row[0] + 12 for row in kept["faces"] if row[1] != 'NEUTRAL')
        at = {name: sorted(frames)[:6] for name, frames in at.items() if frames and name in scene.objects and "aratasi_kind" in scene.objects[name]}
        if not at or not (set(at) | {scene.camera.name}) & set(new + altered):
            return found
        keep = scene.frame_current
        with filming._light_scene():
            for name, frames in at.items():
                seen = []
                for frame in frames:
                    scene.frame_set(round(min(max(frame, scene.frame_start), scene.frame_end)))
                    seen.append(filming.round_face(scene.objects[name]))
                if all(one is None or one > 100 for one in seen):
                    place, looks = filming.face_of(scene.objects[name])
                    found["film", name] = ("The camera never shows the face of {:s} while it speaks or changes: it {:s}. Its face looks to {!s}. Use film with this subject, or "
                                           "set_camera with location {!s} and look_at {!s}, unless it is meant to be like that.".format(
                                               one_line(name), "sees it from behind" if any(seen) else "is not in the picture", rounded(place + looks), rounded(place + looks * 1.5), rounded(place)))
            scene.frame_set(keep)
        return found

    def _tail(self, new, altered):
        """A film that goes on although nobody in it does anything any more."""
        scene, rate, shots = bpy.context.scene, mixing.rate(), filming.shots()
        if not shots or not new + altered:
            return {}
        last, end = timeline.over(), scene.frame_end
        if last is None or end - last <= max(3 * rate, 0.3 * (end - scene.frame_start)):
            return {}
        until, ways = round(last + rate), []
        for begins, ends, camera in shots:
            if begins >= last:
                ways.append("take {:s} away: film with remove true and first_frame {:d}".format(one_line(camera.name), begins))
            elif ends > until:
                ways.append("make {:s} shorter: film again with first_frame {:d} and seconds {:.1f}".format(one_line(camera.name), begins, (until - begins) / rate))
        return {("film", "tail"): "Nothing happens any more after frame {:.0f}, but the film goes on for {:.0f} s, to frame {:d}. {:s}. Or let somebody go on doing something there: act, or "
                                  "small_motion ALIVE.".format(last, (end - last) / rate, end, _capital("; ".join(ways[:6]) or "set the last frame to {:d}".format(until)))}

    def _still(self, now, new, altered):
        moving = [n for n in new + altered if now[n]["poses"] and (n not in self.before or self.before[n]["poses"] != now[n]["poses"]
                                                                or feedback.moved(self.before[n], now[n]))]
        if not moving:
            if _MOVING.search(self.request) and not _something_moves():
                return {("still", ""): "The request seems to ask for movement, but nothing in the scene moves. Use animate, or act for a person, unless "
                                       "it means a thing and not a movement."}
            return {}
        found = {}
        with _frame_kept():
            for name in moving[:20]:
                said = motion.what_shows(bpy.context.scene.objects[name])
                if said:
                    found["still", name] = "The movement of {:s}: {:s}".format(one_line(name), said.replace("WARNING: ", ""))
        return found

    def _still_lined(self):
        """Lines that were to be taken away and are still there."""
        found = {}
        for (name, place), (drawn, uneven) in self._lines.items():
            figure = bpy.context.scene.objects.get(name)
            if figure is None or not wardrobe.is_figure(figure):
                continue
            drawn_now, uneven_now = _creased(figure, place)
            left = []
            if drawn > 2e-5 and drawn_now > max(0.45 * drawn, 2e-5):
                left.append("the lines drawn in the skin are still {:.0f} % as deep".format(100 * drawn_now / drawn))
            if uneven > 3e-4 and uneven_now > max(0.6 * uneven, 3e-4):
                left.append("the shape there is still {:.2f} mm uneven (it was {:.2f} mm)".format(uneven_now * 1000, uneven * 1000))
            if left:
                found["lines", name + " " + place] = (
                    "The request asks for the {:s} of {:s} to go, but {:s}. Call mark with name {!r} and place {:s}, then edit_part with do HEAL on that part, and look "
                    "at it close.".format(place.lower().replace("_", " "), one_line(name), " and ".join(left), name, place))
        return found

    def faults(self):
        """Everything the tests find wrong with what this request did."""
        self._followed += mixing.settle()
        now, new, altered, _gone = self._compare()
        changed = set(new) | {n for n in altered if feedback.moved(self.before[n], now[n])}
        found = {**self._unasked(now, altered), **self._too_much(now, altered)}
        found.update(feedback.left_open())
        joined = [(points.max(axis=0) - points.min(axis=0), points[:, 2].min()) for n in new + altered
                  if now[n]["type"] == 'MESH' for points in _pieces(bpy.context.scene.objects[n])]
        found.update(plan.faults(now, [([float(v) for v in size], float(bottom)) for size, bottom in joined]))
        found.update(_said_and_measured(self.request, self.before, now, new, altered, self.wide))
        footing = _lost_footing(self.before, now, altered, self.request)
        astray = [name for name in desk.now().strays if motion.is_astray(name)]
        if astray:
            text = tools.astray_text(astray)
            found["astray", desk.now().strays[astray[0]][0]] = text[0].upper() + text[1:]
        names = [n for n in now if _shows(bpy.context.scene.objects[n])]
        standing = _standing(names, now, changed)
        if _AIRBORNE.search(self.request):
            standing = {key: text for key, text in standing.items() if key[0] not in {"air", "tips"}}
        found.update({key: text for key, text in standing.items() if ("footing", key[1]) not in footing})
        found.update(footing)
        found.update(_too_far(now, changed))
        found.update(_doubled({n: now[n] for n in names}, changed))
        found.update(_hidden(names, now, changed))
        found.update(self._unreal(new))
        found.update(_lying(new, now))
        for name in sorted(self.cutters & set(names)):
            planned = desk.now().plan is not None and name in desk.now().plan.parts and not re.search(r"cut|hole|tool|bool", name, re.I)
            if name in new and name.lower() not in self.request.lower() and not planned:
                found["tool", name] = ("{:s} was only there to cut a shape out of another one, and is still seen in the scene. Delete it if it is not "
                                       "needed any more, or say what it is for.".format(one_line(name)))
        found.update(_broken([n for n in new + altered if n not in self.before or self.before[n]["mark"] != now[n]["mark"]][:60]))
        found.update(self._bare(now, new, altered))
        found.update(self._still(now, new, altered))
        found.update(self._heard())
        found.update(self._still_lined())
        found.update({("effect", title): text for title, text in effects.faults().items()})
        found.update({("film", what): text for what, text in footage.faults().items()})
        if _FILM.search(self.request) and (new or altered) and bpy.context.scene.camera is None:
            found["film", ""] = "The request is for a film, but there is no camera, so nothing of it would be seen. Use film with the subject{:s}.".format(
                "" if any(o.type == 'LIGHT' for o in bpy.context.scene.objects) else ", and set_lighting, because there is no light either")
        found.update(_unmeasured([n for n in new + altered if now[n]["type"] == 'MESH' and (n not in self.before or self.before[n]["mark"] != now[n]["mark"])]))
        found.update(self._faces(new, altered))
        found.update(self._tail(new, altered))
        doctor.scan(bpy.context)
        found.update({("scene", issue.key): issue.text for issue in doctor.issues
                      if issue.key.startswith(("inside:", "images")) and issue.key not in self._issues})
        return _together(found)

    def facts(self):
        """What the request really did, in plain measured lines."""
        now, new, altered, gone = self._compare()
        objects = bpy.context.scene.objects
        lines = []
        shapes = [n for n in now if objects[n].type == 'MESH' and len(objects[n].data.polygons)]
        number = {name: i for i, name in enumerate(shapes)}
        touching = _Touching([(now[n]["low"], now[n]["high"]) for n in shapes]) if shapes else None
        told, more = [], {}
        for name in new + altered:
            folder = repeating.set_out(objects[name])
            first = re.sub(r"\.\d{3,}$", "", name)
            if folder is not None and first != name and first in now and objects[first].data == objects[name].data and feedback.agree(
                    list(now[first]["own"]), list(now[name]["own"]), 0.01 * max(now[first]["own"])):
                more[first] = more.get(first, 0) + 1  # Said once, with the first of them.
            else:
                told.append(name)
        for name in told[:40]:
            item, obj = now[name], objects[name]
            line = "- {:s}{:s}: ".format(one_line(name), " (new)" if name in new else "")
            pieces = _pieces(obj) if name in number else []
            if name in number:
                x, y, z = item["own"] if feedback.turned(item) else item["size"]
                line += "{:.6g} wide in x, {:.6g} deep in y, {:.6g} high{:s}; ".format(
                    x, y, z, " itself, and turned, so it takes up {!s}".format(rounded(item["size"])) if feedback.turned(item) else "")
                z = item["size"].z
                posture = _posture(item["size"])
                line += posture + "; " if posture else ""
                line += "from z {:.6g} up to z {:.6g}".format(item["low"].z, item["high"].z)
                fine = float(touching.fine[number[name]])
                beside = [shapes[i] for i in touching[number[name]]]
                below = [n for n in beside if abs(now[n]["high"].z - item["low"].z) <= fine + 0.02 * z]
                line += "; stands on " + (_listed(below) if below else "the floor") if below or abs(item["low"].z) < fine * 1.5 else ""
                rest = [n for n in beside if n not in below]
                line += "; touches " + _listed(rest) if rest else ""
            else:
                line += "{:s} at {!s}".format(obj.type.lower(), rounded(item["at"]))
            line += "; material " + _listed(item["materials"], 2) if item["materials"] else ""
            over = labels.told(bpy.context.scene.objects.get(name))
            line += "; on it: " + over if over else ""
            line += "; moves from frame {:d} to {:d}".format(item["poses"][0], item["poses"][-1]) if len(item["poses"]) > 1 else ""
            old = self.before.get(name) if self.before else None
            if old and feedback.moved(old, now[name]):
                line += "; before, its size was {!s} and its centre {!s}, now {!s} and {!s}".format(*(
                    rounded(one) for one in (
                        old["size"], (old["low"] + old["high"]) / 2, item["size"], (item["low"] + item["high"]) / 2)))
            if name in more:
                line += "; with {:d} copies of the same shape and size".format(more[name])
            lines.append(line)
            for i, points in enumerate(pieces[:20]):
                low, high = points.min(axis=0), points.max(axis=0)
                size = Vector(high - low)
                posture = _posture(size)
                lines.append("  - piece {:d}: {:.6g} by {:.6g} by {:.6g} high; {:s}from z {:.6g} up to z {:.6g}, centre at x {:.6g}, y {:.6g}".format(
                    i + 1, *size, posture + "; " if posture else "", low[2], high[2], *((low + high) / 2)[:2]))
        if len(told) > 40:
            lines.append("- and {:d} more".format(len(told) - 40))
        if gone:
            lines.append("- removed: " + _listed(gone, 12))
        lines += ["- " + line for line in [*mixing.listing()[:30], *self._followed[-8:]]]
        return "\n".join(lines)

    # The loop.

    def next(self, said, *, sees=False):
        """
        What to do now that the model says it is finished: ``(message to the model, line for the person)``.
        No message means that the request is over.
        """
        if said.rstrip().endswith("?"):
            return "", ""  # It is asking the person something.
        if not self.changes:
            if self.refused:
                return "", ""
            if self.failed and not self._pushed:
                self._pushed = True
                return _HEAD + "Nothing in the scene was changed, because these steps failed:\n" + self._failures() + \
                    "\nRead why, and do it another way. If it cannot be done, say so plainly.", "Trying another way"
            if not self.failed and not self._pushed and _TASK.search(self.request):
                self._pushed = True
                return _HEAD + "Nothing in the scene was changed. If the request asks for a change, make it now with the tools. If your " \
                    "answer was all that was wanted, give it again in one sentence.", ""
            return "", ""

        faults = self.faults()
        self._ever.update(faults)
        failures = self._failures()
        self.failed.clear()  # Said once: whether it was done another way only the model knows.
        fresh = {key: text for key, text in faults.items() if self._told.get(key) != text}
        if (fresh or failures) and self.rounds < ROUNDS:
            self.rounds += 1
            self._told.update(fresh)
            count = len(fresh) + failures.count("\n- ") + failures.startswith("- ")
            message = _HEAD + "You said the work is finished."
            if fresh:
                message += "\nMeasuring the scene found this:\n" + "\n".join("- " + f for f in fresh.values())
            if failures:
                message += "\nThese steps failed, and nothing shows that they were done another way since:\n" + failures
            if len(fresh) < len(faults):
                message += "\nWhat was found before and you left as it is, is not said again."
            message += "\nPut right what is wrong, with the tools and the numbers above, and leave everything else as it is. If " \
                "something is meant to be that way, leave it. Then give the account of the whole work for the person."
            return message, "Checking the work: {:d} {:s} to look at again".format(count, "thing" if count == 1 else "things")
        if self.reviews < REVIEWS and self._reviewed_at != self.changes:
            self.reviews += 1
            self._reviewed_at = self.changes
            return self._review(sees), "Checking the work against what you asked for"
        if self.trades is None:
            _now, new, _altered, _gone = self._compare()
            planned = desk.now().plan is not None and any(part.details for part in desk.now().plan.parts.values())
            built = any(_shows(bpy.context.scene.objects[name]) for name in new)
            self.trades = experts.for_request(self.request, made=bool(new), sees=sees, planned=planned, built=built, style=style.of(self.request)) \
                if state.data.get("assistant_experts", True) else []
        if self.trades and not self.refused:
            _key, name, task = self.trades.pop(0)
            self.rounds = min(self.rounds, ROUNDS - 1)  # What a trade changes is measured again.
            self._reviewed_at = self.changes
            details = [one_line("{:s}: {:s}".format(part.name, detail)) for part in (desk.now().plan.parts.values() if desk.now().plan else ())
                       for detail in part.details]
            return _HEAD + experts.message(name, task, details[:24], sees=sees), "Looking at it again as {:s}".format(name)
        return "", self._verdict(faults)

    def _failures(self):
        return "\n".join("- {:s}{:s}: {:s}".format(tool, " " + one_line(about) if about else "", why)
                         for (tool, about), why in list(self.failed.items())[:12])

    def _review(self, sees):
        message = _HEAD + "Compare the result with the request, like someone who sees only the result.\nThe request: \"{:s}\"\n" \
            "What you made or changed, as measured just now:\n{:s}\n".format(self.request.strip()[:2000], self.facts())
        if sees:
            message += "Look at it now: look with view CORNER, then from the side that shows most, and through the camera if a picture " \
                "or a film was asked for. For a detail, look closely with around and width.\n"
        return message + (
            "Ask yourself: Is everything there that was asked for, in the number asked for? Is each part where it is in the real thing, the "
            "right way up, and of a believable size beside the others? Was anything changed that should have stayed?\n"
            "If something is wrong, put it right with the tools, then give the account of the whole work for the person in at most three "
            "sentences. Do not add or embellish anything that was not asked for. If all is right, change nothing and answer with only "
            "these two words: ALL RIGHT")

    @staticmethod
    def agrees(said):
        """Whether these words only confirm the work, so that the person need not read them."""
        return len(said) < 60 and re.match(r"\W*all (is )?right\b", said, re.I) is not None

    def _verdict(self, faults):
        right = len(self._ever.difference(faults))
        put = ", {:d} put right".format(right) if right else ""
        if faults:
            # The first sentence says what is wrong, the rest is advice for the model.
            left = [text.split(". ")[0].rstrip(".") + "." for text in list(faults.values())[:3]]
            return "Checked{:s}. Please look at this yourself: {:s}".format(put, " ".join(left))
        return "Checked{:s}: nothing found wrong. Whether it looks the way you meant is for you to say".format(put)
