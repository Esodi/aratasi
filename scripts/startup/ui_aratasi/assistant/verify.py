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
was found. What is left over is told to the person, not hidden.
"""

import contextlib
import json
import math
import re

import bpy
import numpy
from mathutils import Vector

from .. import doctor, motion
from . import feedback, meshes, tools
from .base import one_line

ROUNDS = 3  # Times the findings of the tests are sent back.
REVIEWS = 2  # Times the model is asked to compare the result with the request.
_MOST = 600  # Shapes looked at. A scene with more is only checked for what does not compare all with all.
_BIG_MESH = 60_000  # Points. Larger ones are not searched for faults, which would hold up the window.

_SMALL = re.compile(r"\b(a (little|bit|touch|tad|hair)|slightly|somewhat)\b", re.I)
_AIRBORNE = re.compile(
    r"\b(float\w*|hover\w*|fl(y|ies|ying)|hang\w*|air|sky|above|ceiling|wall|orbit\w*|space|planets?|clouds?|birds?|moon|"
    r"sun|stars?|balloons?|drones?|rain\w*|snow\w*|fall\w*|drop\w*|levitat\w*|abstract|bubbles?)\b", re.I)
_MOVING = re.compile(r"\b(animat\w+|bounces?|bouncing|spins?|jumps?|hops?|wobbles?|swinging|spinning|jumping)\b", re.I)
_TASK = re.compile(
    r"^\s*(please\s+|now\s+|then\s+|and\s+|ok(ay)?,?\s+|can you\s+|could you\s+)*(make|add|create|build|put|move|turn|rotate|change|"
    r"remove|delete|animate|model|sculpt|paint|colou?r|light|give|set|scale|resize|raise|lower|fix|bring|place)\b", re.I)

# Numbers in the request itself, which the result can be held against.
_AMOUNT = r"(?P<number>\d+(?:[.,]\d+)?)\s*(?P<unit>mm|cm|m|millimet\w+|centimet\w+|met(?:er|re)s?|inch(?:es)?|%|percent)(?!\w)"
_UNITS = {"mm": 0.001, "mi": 0.001, "cm": 0.01, "ce": 0.01, "m": 1.0, "me": 1.0, "in": 0.0254}
_MORE = {"taller": 1, "higher": 1, "longer": 1, "wider": 1, "thicker": 1, "deeper": 1, "bigger": 1, "larger": 1,
         "shorter": -1, "lower": -1, "narrower": -1, "thinner": -1, "shallower": -1, "smaller": -1}
_BY_MORE = (re.compile(_AMOUNT + r"\s+(?P<how>" + "|".join(_MORE) + r")\b", re.I),
            re.compile(r"\b(?P<how>" + "|".join(_MORE) + r")\s+by\s+" + _AMOUNT, re.I))
_THIS_BIG = re.compile(_AMOUNT + r"\s+(?P<how>thick|tall|high|wide|long|deep|across|in diameter)\b", re.I)
_THIS_FAR = re.compile(r"\b(?:move|shift|raise|lift|lower|push|slide)\b[^.,;]{0,60}?\b" + _AMOUNT, re.I)
_THIS_TURN = re.compile(r"\b(?:turn|rotate|tilt)\b[^.,;]{0,60}?\b(?P<number>\d+(?:[.,]\d+)?)\s*(?:degrees?\b|\u00b0)", re.I)

_HEAD = "(This is aratasi checking the work. The person did not write it and does not see it.)\n"


# -----------------------------------------------------------------------------
# What there is

def _length(value):
    return "{:.3g} m".format(value)


def _listed(names, most=4):
    names = [one_line(name) for name in names]
    rest = len(names) - most
    return ", ".join(names[:most]) + (" and {:d} more".format(rest) if rest > 0 else "")


def _shows(obj):
    """Not a helper, such as a hidden shape that only cuts a hole."""
    return obj.visible_get() and not obj.hide_render and obj.display_type not in {'WIRE', 'BOUNDS'}


# -----------------------------------------------------------------------------
# The tests. Each returns sentences a model can act on, with the numbers in them, by what is wrong with which thing.

def _touching(shapes):
    """Which of ``shapes``, as (low, high) rows, touch or overlap: a square table of yes and no."""
    low = numpy.array([tuple(s[0]) for s in shapes])
    high = numpy.array([tuple(s[1]) for s in shapes])
    slack = 0.001 + 0.005 * (high - low).min(axis=1)
    gap = numpy.maximum(low[:, None, :] - high[None, :, :], low[None, :, :] - high[:, None, :]).max(axis=2)
    return gap <= numpy.maximum(slack[:, None], slack[None, :]), gap


class _Item:
    """A thing to be judged by where it is: an object, or one of the separate pieces joined into it."""

    def __init__(self, label, owner, low, high, points, *, piece=False):
        self.label, self.owner, self.low, self.high = label, owner, low, high
        self.size = high - low
        self.points = points  # In the world, or None if they were not read.
        self.piece = piece

    def flat_top(self, low, high):
        """Whether its top is flat over the ground from ``low`` to ``high``, so that something can stand there."""
        if self.points is None:
            return False
        top = self.points[self.points[:, 2] > self.high.z - 0.002 - 0.01 * self.size.z]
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


def _items(names, state, changed):
    items = []
    for name in names:
        obj = bpy.context.scene.objects[name]
        if obj.type != 'MESH' or not obj.data.polygons:
            continue
        pieces = _pieces(obj) if name in changed else []
        for i, points in enumerate(pieces):
            low, high = Vector(points.min(axis=0)), Vector(points.max(axis=0))
            items.append(_Item("piece {:d} of {:s} ({:.3g} by {:.3g} by {:.3g} high)".format(
                i + 1, one_line(name), *(high - low)), name, low, high, points, piece=True))
        if not pieces:
            items.append(_Item(one_line(name), name, state[name]["low"], state[name]["high"],
                               _points(obj) if len(obj.data.vertices) <= _BIG_MESH else None))
    return items


def _standing(names, state, changed):
    """Things that hang in the air, reach under the floor, sink into what is below, or stand where they should be carried."""
    objects = bpy.context.scene.objects
    items = _items(names, state, changed)
    if not items or len(items) > _MOST:
        return {}
    found = {}
    touching, gap = _touching([(item.low, item.high) for item in items])
    numbers = range(len(items))
    how = " To move a piece, choose its points with select_mesh and use move_vertices." if any(i.piece for i in items) else ""

    # A flat thing at the bottom of three or more taller ones is a seat or a top left lying on the floor.
    lying = set()
    for i in numbers:
        flat = items[i]
        near = 0.002 + 0.02 * flat.size.z
        legs = [j for j in numbers if j != i and touching[i, j] and abs(items[j].low.z - flat.low.z) < near
                and items[j].size.z > flat.size.z * 2 and items[j].size.x < flat.size.x * 0.4 and items[j].size.y < flat.size.y * 0.4]
        if len(legs) >= 3 and any(items[n].owner in changed for n in (i, *legs)):
            top = min(items[j].high.z for j in legs)
            lying.update([i, *legs])
            found["lies", flat.label] = (
                "{:s} lies at the feet of {:s}, with its bottom at z {:.3g}. If they carry it, as legs carry a seat or a table top, "
                "its bottom belongs at z {:.3g}: move it up by {:.3g}, and with it whatever stands on it.{:s}".format(
                    flat.label, _listed([items[j].label for j in legs]), flat.low.z, top, top - flat.low.z, how))

    for i in numbers:
        item = items[i]
        if item.owner not in changed or i in lying or feedback.goes_along(objects[item.owner]):
            continue
        if item.low.z < -max(0.002, 0.02 * item.size.z) and item.size.z > 1e-4:
            found["under", item.label] = "{:s} reaches {:s} under the floor (z 0). Move it up by {:.3g}, unless that is wanted.{:s}".format(
                item.label, _length(-item.low.z), -item.low.z, how)
            continue
        for j in numbers:
            other = items[j]
            # Pieces of one shape may run into each other: that is how they are held together.
            if i == j or j in lying or not touching[i, j] or other.owner == item.owner:
                continue
            depth = other.high.z - item.low.z
            within = all(other.low[k] <= item.low[k] + 1e-4 and item.high[k] <= other.high[k] + 1e-4 for k in (0, 1))
            # Its bottom in the upper part of something: not a stick pushed deep into it, which may be meant. And only
            # where the top is flat: a head has to sink into its body a little.
            if within and other.low.z + 1e-3 < item.low.z and max(0.003, 0.03 * item.size.z) < depth < item.size.z * 0.5 \
                    and other.flat_top(item.low, item.high):
                found["sunk", item.label] = (
                    "{:s} is sunk {:s} into {:s}, whose top is z {:.4g}. If it stands on it, move it up by {:.3g}.{:s}".format(
                        item.label, _length(depth), other.label, other.high.z, depth, how if item.piece else ""))
                break

    # Whatever hangs together with the floor, or with something that was there before, is held.
    held = {i for i in numbers if items[i].low.z <= 0.002 + 0.01 * items[i].size.z or
            items[i].owner not in changed or feedback.carried(objects[items[i].owner])}

    def spread(group, allowed):
        front = list(group)
        while front:
            for j in numpy.nonzero(touching[front.pop()])[0].tolist():
                if j not in group and j in allowed:
                    group.add(j)
                    front.append(j)
        return group

    loose = set(numbers) - spread(held, set(numbers))
    while loose:
        group = spread({min(loose)}, loose)
        loose -= group
        own_names = [items[i].label for i in sorted(group)]
        text = "{:s} {:s} in the air, touching nothing: the lowest point is z {:.3g}".format(
            _listed(own_names), "hangs" if len(group) == 1 else "hang", min(items[i].low.z for i in group))
        others = [i for i in numbers if i not in group]
        if others:
            own, nearest = min(((i, j) for i in group for j in others), key=lambda pair: gap[pair])
            a, b = items[own], items[nearest]
            steps = []
            for k, axis in enumerate("xyz"):
                if b.low[k] > a.high[k]:
                    steps.append("{:+.3g} in {:s}".format(b.low[k] - a.high[k], axis))
                elif a.low[k] > b.high[k]:
                    steps.append("{:+.3g} in {:s}".format(b.high[k] - a.low[k], axis))
            text += ". The nearest thing is {:s}; moving by {:s} would make them touch".format(b.label, " and ".join(steps))
        found["air", own_names[0]] = text + ". Put right what should be held up, unless it is meant to float.{:s}".format(
            how if any(items[i].piece for i in group) else "")
    return found


def _amount(match):
    """``(metres or None, factor or None)`` of a number with its unit."""
    number, unit = float(match["number"].replace(",", ".")), match["unit"].lower()
    if unit in {"%", "percent"}:
        return None, number / 100
    return number * _UNITS[unit[:2] if unit != "m" else "m"], None


def _sides(how, item):
    """Which measures of a thing a word like 'thicker' can mean, as (name, how to read it)."""
    own = [("width", lambda s: s["own"][0]), ("depth", lambda s: s["own"][1]), ("height", lambda s: s["own"][2])]
    order = sorted(range(3), key=lambda i: item["own"][i])
    if how.startswith(("thick", "thin")):  # A rod has two thin sides.
        return [own[i] for i in order[:2] if item["own"][i] <= item["own"][order[0]] * 1.5 + 1e-6]
    if how.startswith(("wide", "narrow", "across", "in diameter")):
        return own[:2] + [("width in x", lambda s: s["size"][0]), ("width in y", lambda s: s["size"][1])]
    if how.startswith(("tall", "high", "low")):
        return [("height", lambda s: s["size"][2]), ("top", lambda s: s["high"].z), ("bottom", lambda s: s["low"].z), own[2]]
    if how.startswith(("long", "short")):
        return [own[order[2]], ("height", lambda s: s["size"][2])]
    return own


def _said_and_measured(request, before, now, new, altered):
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
                return abs(new_value - old - goal) <= abs(goal) * 0.03 + 1e-4
            if not any(fits(n, read) for n in whole for _side, read in _sides(how, before[n])):
                found["said", match[0].lower()] = "The request says \"{:s}\", but nothing changed like that. Measured: {:s}. Which side is " \
                    "meant by \"{:s}\"? {:s}. Undo the wrong change.".format(
                        one_line(match[0]), "; ".join("{:s} size {!s} -> {!s}".format(
                            one_line(n), [round(v, 4) for v in before[n]["own"]], [round(v, 4) for v in now[n]["own"]]) for n in whole[:4]), how,
                        "; ".join("of {:s} its {:s}".format(one_line(n), " or ".join(dict.fromkeys(
                            side for side, _read in _sides(how, before[n])))) for n in whole[:4]))
        for match in _THIS_FAR.finditer(request):
            metres, _factor = _amount(match)
            if metres is None or match["number"] in "".join(m[0] for p in _BY_MORE for m in p.finditer(request)):
                continue
            steps = {n: (now[n]["low"] + now[n]["high"] - before[n]["low"] - before[n]["high"]) / 2 for n in whole}
            near = metres * 0.03 + 1e-4
            if not any(abs(v - metres) <= near for step in steps.values() for v in (step.length, *map(abs, step))):
                found["said", match[0].lower()] = "The request says \"{:s}\". Measured: {:s}.".format(one_line(match[0]), "; ".join(
                    "{:s} moved by {!s}".format(one_line(n), [round(v, 4) for v in step]) for n, step in list(steps.items())[:4]))
        for match in _THIS_TURN.finditer(request):
            goal = math.radians(float(match["number"].replace(",", ".")) % 360)
            goal = min(goal, math.tau - goal)
            turns = {}
            for n in whole:
                angle = before[n]["turn"].rotation_difference(now[n]["turn"]).angle
                turns[n] = min(angle, math.tau - angle)
            if not any(abs(angle - goal) < 0.01 for angle in turns.values()):
                found["said", match[0].lower()] = "The request says \"{:s}\". Measured: {:s}.".format(one_line(match[0]), "; ".join(
                    "{:s} turned by {:.4g} degrees".format(one_line(n), math.degrees(angle)) for n, angle in list(turns.items())[:4]))
    made = [n for n in new + altered if now[n]["type"] in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}]
    if made:
        low = Vector([min(now[n]["low"][i] for n in made) for i in range(3)])
        high = Vector([max(now[n]["high"][i] for n in made) for i in range(3)])
        together = {"low": low, "high": high, "size": high - low, "own": high - low}
        for match in _THIS_BIG.finditer(request):
            metres, _factor = _amount(match)
            how = match["how"].lower()
            if metres is None or any(
                    abs(read(item) - metres) <= metres * 0.03 + 1e-4 for item in (together, *(now[n] for n in made))
                    for _side, read in _sides(how, item)):
                continue
            found["said", match[0].lower()] = "The request says \"{:s}\", but nothing measures that. Measured: all together {!s}; {:s}.".format(
                one_line(match[0]), [round(v, 4) for v in together["size"]], "; ".join(
                    "{:s} {!s}".format(one_line(n), [round(v, 4) for v in now[n]["own"]]) for n in made[:8]))
    return found


def _lost_footing(before, now, altered, request):
    """What stood on something, was changed or left behind, and does not stand on it any more."""
    found = {}
    moving = re.search(r"\b(move|lift|raise|up|higher|lower|away|put|place|on|off)\b", request, re.I)
    for name, other, gap in feedback.lost_footing(before, now, altered):
        if moving and name in altered and (before[name]["own"] - now[name]["own"]).length < 1e-4 and other not in altered:
            continue  # It was only moved, which is what was asked for.
        found["footing", name] = "{:s} stood on {:s}. Now its bottom is {:.3g} m {:s} it. Move it by {:+.3g} in z, unless it is meant to be " \
            "so.".format(one_line(name), one_line(other), abs(gap), "above" if gap > 0 else "below the top of", -gap)
    return found


def _doubled(state, changed):
    """The same thing made twice in one place."""
    seen, found = {}, {}
    objects = bpy.context.scene.objects
    for name in state:
        if objects[name].type != 'MESH' or state[name]["size"].length < 1e-6:
            continue
        key = tuple(round(v, 4) for v in (*state[name]["low"], *state[name]["high"])) + (len(objects[name].data.vertices),)
        if key in seen and (name in changed or seen[key] in changed):
            found["twice", name] = ("{:s} and {:s} are in the same place and have the same size. Remove one if it was made twice.".format(
                one_line(seen[key]), one_line(name)))
        seen.setdefault(key, name)
    return found


def _broken(names):
    """Meshes with faults that show, or that a printer or a later step trips over."""
    found = {}
    for name in names:
        obj = bpy.context.scene.objects[name]
        if obj.type != 'MESH' or not 0 < len(obj.data.vertices) <= _BIG_MESH:
            continue
        with meshes._open(obj) as mesh:
            loose = sum(not v.link_edges for v in mesh.verts) if mesh.faces else 0
            flat = sum(f.calc_area() < 1e-12 for f in mesh.faces)
            closed = bool(mesh.faces) and all(e.is_manifold for e in mesh.edges)
            inward = closed and mesh.calc_volume(signed=True) < 0
        if inward:
            found["inward", name] = ("{:s} is inside out: its faces point inwards. mesh.normals_make_consistent in EDIT mode, with everything "
                         "selected, puts that right.".format(one_line(name)))
        if loose:
            found["loose", name] = ("{:s} has {:d} loose points that belong to no face. mesh.delete_loose removes them.".format(
                one_line(name), loose))
        if flat:
            found["flat", name] = ("{:s} has {:d} faces with no area. mesh.dissolve_degenerate removes them.".format(one_line(name), flat))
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
    return bool(scene.rigidbody_world) or any(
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


class Check:
    """Follows one request, from its first change to the end."""

    def __init__(self, request):
        self.request = request
        motion.strays.clear()
        feedback.open_deviations.clear()
        self.before = None  # The scene as the request found it, once something is about to change.
        self.calls = ""  # Everything that was asked of the tools, to see which things were meant.
        self.failed = {}  # (tool, thing) -> what went wrong and was not done since.
        self.rounds = self.reviews = 0
        self.changes = 0
        self._reviewed_at = -1
        self._issues = set()  # Health problems the scene had already.
        self._sent = None  # What the tests found last time.
        self._ever = set()
        self._pushed = False
        self._script = False
        self.refused = False  # The person said no to a step, so nothing is asked for again.

    def starts(self):
        """Before the first change."""
        if self.before is None:
            self.before = feedback.snapshot()
            doctor.scan(bpy.context)
            self._issues = {issue.key for issue in doctor.issues}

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
        self.calls += json.dumps(arguments, ensure_ascii=False, default=str) + "\n"
        for key in [key for key in self.failed if key[0] == name or (about and key[1] == about)]:
            del self.failed[key]

    # What changed.

    def _compare(self):
        now = feedback.snapshot()
        before = self.before or {}
        new = [n for n in now if n not in before]
        altered = [n for n in now if n in before and (
            feedback.moved(before[n], now[n]) or any(before[n][k] != now[n][k] for k in ("mark", "poses", "materials", "modifiers")))]
        gone = [n for n in before if n not in now]
        return now, new, altered, gone

    def _meant(self, name):
        """Whether a step or the request named ``name``, or something it belongs to."""
        obj = bpy.context.scene.objects.get(name)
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
                                 one_line(name), *([round(v, 4) for v in one] for one in (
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
                if old["size"][i] > 1e-4 and not 0.65 < new["size"][i] / old["size"][i] < 1.5:
                    found["much", name] = ("The request asks for a small change, but the {:s} size of {:s} went from {:.4g} to {:.4g}. "
                                 "About 5 to 10 percent is a small change.".format(
                                     axis, one_line(name), old["size"][i], new["size"][i]))
        return found

    def _still(self, now, new, altered):
        moving = [n for n in new + altered if now[n]["poses"] and (n not in self.before or self.before[n]["poses"] != now[n]["poses"]
                                                                or feedback.moved(self.before[n], now[n]))]
        if not moving:
            if _MOVING.search(self.request) and not _something_moves():
                return {("still", ""): "The request seems to ask for movement, but nothing in the scene moves. Use animate, unless "
                                       "it means a thing and not a movement."}
            return {}
        found = {}
        with _frame_kept():
            for name in moving[:20]:
                said = motion.what_shows(bpy.context.scene.objects[name])
                if said:
                    found["still", name] = "The movement of {:s}: {:s}".format(one_line(name), said.replace("WARNING: ", ""))
        return found

    def faults(self):
        """Everything the tests find wrong with what this request did."""
        now, new, altered, _gone = self._compare()
        changed = set(new) | {n for n in altered if feedback.moved(self.before[n], now[n])}
        found = {**self._unasked(now, altered), **self._too_much(now, altered)}
        found.update(feedback.left_open())
        found.update(_said_and_measured(self.request, self.before, now, new, altered))
        footing = _lost_footing(self.before, now, altered, self.request)
        astray = [name for name in motion.strays if motion.is_astray(name)]
        if astray:
            text = tools.astray_text(astray)
            found["astray", motion.strays[astray[0]][0]] = text[0].upper() + text[1:]
        names = [n for n in now if _shows(bpy.context.scene.objects[n])]
        standing = _standing(names, now, changed)
        if _AIRBORNE.search(self.request):
            standing = {key: text for key, text in standing.items() if key[0] != "air"}
        found.update({key: text for key, text in standing.items() if ("footing", key[1]) not in footing})
        found.update(footing)
        found.update(_doubled({n: now[n] for n in names}, changed))
        found.update(_broken([n for n in new + altered if n not in self.before or self.before[n]["mark"] != now[n]["mark"]][:60]))
        found.update(self._still(now, new, altered))
        doctor.scan(bpy.context)
        found.update({("scene", issue.key): issue.text for issue in doctor.issues
                      if issue.key.startswith(("inside:", "images")) and issue.key not in self._issues})
        return found

    def facts(self):
        """What the request really did, in plain measured lines."""
        now, new, altered, gone = self._compare()
        objects = bpy.context.scene.objects
        lines = []
        shapes = [n for n in now if objects[n].type == 'MESH' and len(objects[n].data.polygons)][:_MOST]
        number = {name: i for i, name in enumerate(shapes)}
        touching = _touching([(now[n]["low"], now[n]["high"]) for n in shapes])[0] if shapes else None
        for name in (new + altered)[:40]:
            item, obj = now[name], objects[name]
            line = "- {:s}{:s}: ".format(one_line(name), " (new)" if name in new else "")
            pieces = _pieces(obj) if name in number else []
            if name in number:
                x, y, z = item["size"]
                line += "{:.3g} wide in x, {:.3g} deep in y, {:.3g} high; ".format(x, y, z)
                posture = _posture(item["size"])
                line += posture + "; " if posture else ""
                line += "from z {:.3g} up to z {:.3g}".format(item["low"].z, item["high"].z)
                beside = [n for n in shapes if n != name and touching[number[name], number[n]]]
                below = [n for n in beside if abs(now[n]["high"].z - item["low"].z) <= 0.002 + 0.02 * z]
                line += "; stands on " + (_listed(below) if below else "the floor") if below or abs(item["low"].z) < 0.003 else ""
                rest = [n for n in beside if n not in below]
                line += "; touches " + _listed(rest) if rest else ""
            else:
                line += "{:s} at {!s}".format(obj.type.lower(), [round(v, 3) for v in item["at"]])
            line += "; material " + _listed(item["materials"], 2) if item["materials"] else ""
            line += "; moves from frame {:d} to {:d}".format(item["poses"][0], item["poses"][-1]) if len(item["poses"]) > 1 else ""
            old = self.before.get(name) if self.before else None
            if old and feedback.moved(old, now[name]):
                line += "; before, its size was {!s} and its centre {!s}, now {!s} and {!s}".format(*(
                    [round(v, 4) for v in one] for one in (
                        old["size"], (old["low"] + old["high"]) / 2, item["size"], (item["low"] + item["high"]) / 2)))
            lines.append(line)
            for i, points in enumerate(pieces[:20]):
                low, high = points.min(axis=0), points.max(axis=0)
                size = Vector(high - low)
                posture = _posture(size)
                lines.append("  - piece {:d}: {:.3g} by {:.3g} by {:.3g} high; {:s}from z {:.3g} up to z {:.3g}, centre at x {:.3g}, y {:.3g}".format(
                    i + 1, *size, posture + "; " if posture else "", low[2], high[2], *((low + high) / 2)[:2]))
        if len(new) + len(altered) > 40:
            lines.append("- and {:d} more".format(len(new) + len(altered) - 40))
        if gone:
            lines.append("- removed: " + _listed(gone, 12))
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
        if (faults or failures) and faults != self._sent and self.rounds < ROUNDS:
            self.rounds += 1
            self._sent = faults
            count = len(faults) + failures.count("\n- ") + failures.startswith("- ")
            message = _HEAD + "You said the work is finished."
            if faults:
                message += "\nMeasuring the scene found this:\n" + "\n".join("- " + f for f in faults.values())
            if failures:
                message += "\nThese steps failed, and nothing shows that they were done another way since:\n" + failures
            message += "\nPut right what is wrong, with the tools and the numbers above, and leave everything else as it is. If " \
                "something is meant to be that way, leave it. Then give the account of the whole work for the person."
            return message, "Checking the work: {:d} {:s} to look at again".format(count, "thing" if count == 1 else "things")
        if self.reviews < REVIEWS and self._reviewed_at != self.changes:
            self.reviews += 1
            self._reviewed_at = self.changes
            return self._review(sees), "Checking the work against what you asked for"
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
