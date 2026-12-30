# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The numbers a piece of work is made to.

People seldom give measures. The model decides them itself before it begins, from what the
thing is in the real world, and writes them down here. From then on they are what the work is
measured against: after every step that touches a planned part, and again at the end. The plan
is checked too: parts that rest on each other have to add up.
"""

import contextlib
import math
import re

import bpy

from .. import desk, motion
from . import feedback, skeleton
from .base import ToolError, one_line, touch

_SIDES = ("width", "depth", "height")
_IN_A_WALL = re.compile(r"window|\bdoor|\bpanes?\b|mirror|poster|painting|billboard|shutter", re.IGNORECASE)
_MAY_LIE = re.compile(r"sill|ledge|sky|roof|floor|handle|knob|hinge|\bmat\b|step|head|lintel|threshold|rail|\bbar\b|bolt|screw|shelf|trap|hatch|opening|cut",
                      re.IGNORECASE)


class Part:
    def __init__(self, name):
        self.name = name
        self.size = None
        self.bottom = None
        self.worked_out = False  # Its bottom follows from what it is on, and was not given.
        self.hole = None  # The inside diameter of a ring or tube.
        self.middle = None  # Of its base: x and y.
        self.on = ""
        self.material = ""
        self.details = []
        self.tolerance = None

    def wanted(self):
        """What to measure, as :class:`feedback.Expected`."""
        found = []

        def want(what, value, read=None):
            # Half a millimetre is nothing on a table and a third of a small gem.
            near = self.tolerance if self.tolerance is not None else max(min(5e-4, 0.02 * max(self.size or [abs(value) or 1.0])), abs(value) * 5e-3)
            found.append(feedback.Expected(self.name, what, value, read or (lambda: feedback.quantity(self.name, what)), near=near))
        made = bpy.context.scene.objects.get(self.name)
        # How wide a figure is follows from its height: a guess at it, held against the figure, would only get it squashed.
        figure = made is not None and skeleton.LANDMARKS in made
        own = self.size and not figure and self.turned(made)
        for i, (what, value) in enumerate(zip(_SIDES, self.size or ())):
            if value > 0 and not (figure and what != _SIDES[2]):  # 0 leaves a side open.
                want(what, value, (lambda i=i: float(bpy.context.scene.objects[self.name].dimensions[i])) if own else None)
        if self.bottom is not None and not (self.worked_out and self.at_the_side()):
            want("bottom", self.bottom)
            thin = min((v for v in self.size or () if v > 0), default=0)
            if thin and self.tolerance is None:  # High up is no excuse for a gap: what counts is how thick the part is.
                found[-1].near = max(min(5e-4, 0.02 * max(self.size)), thin * 5e-3, abs(self.bottom) * 1e-6)
        if self.hole:
            want("hole", self.hole)
        return found

    def turned(self, made):
        """Whether it was planned as it is by itself, and is turned in the scene: a chair at the end of a table is as wide as the others."""
        if made is None or made.type == 'EMPTY' or not any(abs(a) > 1e-3 for a in made.matrix_world.to_euler()):
            return False
        low, high = motion._bounds(made)
        asked = [i for i in range(3) if self.size[i] > 0]
        by_itself, in_the_room = (sum(abs(sides[i] - self.size[i]) for i in asked) for sides in (made.dimensions, high - low))
        return by_itself < in_the_room

    def at_the_side(self):
        """Whether it is held by the side of what it is on, as a window by its wall, and not by the top of it."""
        objects = bpy.context.scene.objects
        if self.name not in objects or self.on not in objects:
            return False
        (low, high), (under, over) = motion._bounds(objects[self.name]), motion._bounds(objects[self.on])
        near = touch(max(high - low), 1e-5)
        return all(low[i] <= over[i] + near and under[i] <= high[i] + near for i in range(3)) and high.z <= over.z + near and low.z >= under.z - near

    def words(self):
        text = "{:s}:".format(one_line(self.name))
        if self.size:
            text += " " + ", ".join("{:g} {:s}".format(v, word) for v, word in zip(self.size, ("wide", "deep", "high")) if v > 0)
        if self.bottom is not None:
            if self.worked_out:
                text += ", its bottom at z {:g} if it stands on top of {:s}, anywhere on its side if it is fixed there".format(self.bottom, one_line(self.on))
            else:
                text += ", from z {:g}{:s}".format(self.bottom, " up to z {:g}".format(round(self.bottom + self.size[2], 5)) if self.size and self.size[2] > 0 else "")
        if self.hole:
            text += ", with a hole {:g} wide through it".format(self.hole)
        if self.on and not self.worked_out:
            text += ", on " + one_line(self.on)
        if self.material:
            text += ", " + one_line(self.material)
        if self.details:
            text += "; details: " + ", ".join(one_line(d) for d in self.details)
        return text


def lying(name, size):
    """The size that something for a wall would have standing in it, if it is lying flat. ``None`` if it stands or may lie."""
    wide, deep, high = size
    if not _IN_A_WALL.search(name.replace("_", " ")) or _MAY_LIE.search(name.replace("_", " ")) or not 0 < high < 0.25 * min(wide, deep):
        return None
    return [wide, high, deep]


def _plain(name):
    """A name without number and spacing: "Window_Frame_01" and "window frame" are the same part."""
    return re.sub(r"[\s._-]+", "", re.sub(r"[\s._-]*\d+$", "", name)).lower()


def _adopt(names):
    """What was planned as "Window_Frame" and made as "Window_Frame_01" is that part."""
    here, objects = desk.now(), bpy.context.scene.objects
    for part in [name for name in here.plan.parts if name not in objects]:
        made = next((name for name in names if name in here.made and name in objects and name not in here.plan.parts and _plain(name) == _plain(part)), None)
        if made is not None:
            here.plan.renamed(part, made)


class Plan:
    def __init__(self):
        self.goal = ""
        self.parts = {}
        self.values = []

    def words(self):
        lines = [self.goal and "Goal: " + one_line(self.goal)] + ["- " + part.words() for part in self.parts.values()]
        lines += ["- {:s} {:s} = {:g}".format(one_line(v["name"]), v["what"], v["value"]) for v in self.values]
        return "\n".join(line for line in lines if line)

    def renamed(self, old, new):
        if old in self.parts and new not in self.parts:
            self.parts = {new if name == old else name: part for name, part in self.parts.items()}
            self.parts[new].name = new
        for part in self.parts.values():
            part.on = new if part.on == old else part.on
        self.values = [{**value, **{key: new for key in ("name", "other") if value.get(key) == old}} for value in self.values]

    def add_up(self):
        """What in the plan itself cannot be."""
        wrong = []
        for part in self.parts.values():
            upright = lying(part.name, part.size) if part.size else None
            if upright:
                wrong.append("{:s} is {:g} deep and only {:g} high, so it would lie flat. size is [width, depth, height]: to stand in a wall it is "
                             "[{:g}, {:g}, {:g}]".format(one_line(part.name), part.size[1], part.size[2], *upright))
            if part.hole and part.size and min(v for v in (*part.size[:2], math.inf) if v > 0) <= part.hole:
                wrong.append("the hole in {:s} is {:g} wide, so its width and depth, {:g}, have to be larger: the hole and two times how thick the "
                             "ring is".format(one_line(part.name), part.hole, part.size[0]))
            below = self.parts.get(part.on)
            if part.on and below is None:
                wrong.append("{:s} rests on {:s}, which is not in the plan".format(one_line(part.name), one_line(part.on)))
            elif below is not None and None not in (part.bottom, below.bottom) and below.size and below.size[2] > 0:
                top = below.bottom + below.size[2]
                if abs(part.bottom - top) > 5e-4:
                    wrong.append("{:s} rests on {:s}, whose top is z {:g}, but its own bottom is z {:g}".format(
                        one_line(part.name), one_line(part.on), round(top, 5), part.bottom))
        return wrong


def make(args):
    """The tool ``plan``: begin a plan, or change the parts that are named."""
    plan = desk.now().plan
    fresh = plan is None or args.get("start_over")
    if fresh:
        plan = Plan()
    parts = dict(plan.parts)
    for item in args.get("parts") or ():
        old = parts.get(item["name"])
        part = Part(item["name"])
        if old is not None:
            part.__dict__.update(old.__dict__)
        if "size" in item:
            if len(item["size"]) != 3 or any(v < 0 for v in item["size"]):
                raise ToolError("the size of {:s} needs width, depth and height in metres".format(one_line(part.name)))
            part.size = [float(v) for v in item["size"]]
        for key in ("bottom", "hole", "on", "material", "details", "tolerance"):
            if key in item:
                setattr(part, key, item[key])
        if "bottom" in item:
            part.worked_out = False
        elif part.worked_out and ("on" in item or "size" in item):
            part.bottom = None  # To be worked out again.
        on = str(part.on).strip().lower()
        if on in {"n/a", "na", "none", "null", "nothing", "-", "ground", "floor", "the ground", "the floor"} and part.on not in parts:
            if part.bottom is None and ("ground" in on or "floor" in on):
                part.bottom = 0.0
            part.on = ""
        if part.hole and part.size and all(abs(v - part.hole) <= 0.01 * part.hole for v in part.size):
            part.hole = None  # The width of a ball or a stone, given a second time.
        parts[part.name] = part
    # A part that rests on another begins where that one ends, so its bottom need not be worked out.
    for _ in parts:
        for part in parts.values():
            below = parts.get(part.on)
            if part.bottom is None and below is not None and below is not part and below.size and below.size[2] > 0 and below.bottom is not None:
                part.bottom, part.worked_out = round(below.bottom + below.size[2], 6), True
    for name in args.get("remove") or ():
        parts.pop(name, None)
    if not parts and not args.get("values"):
        raise ToolError("give the parts with their sizes in metres")
    plan.goal = args.get("goal", plan.goal)
    plan.parts = parts
    for value in args.get("values") or ():
        plan.values = [v for v in plan.values if (v["name"], v["what"]) != (value["name"], value["what"])] + [value]
    desk.now().plan = plan
    text = ("planned" if fresh else "changed the plan") + ". From now on the work is measured against it:\n" + plan.words()
    wrong = plan.add_up()
    loose = [one_line(part.name) for part in parts.values() if part.bottom is None and part.size]
    if loose:
        text += "\nNOTE: nothing says how high {:s} belongs. Give bottom, the z of its lowest point (0 for what stands on the floor), or on, the " \
            "part it rests on".format(", ".join(loose[:8]))
    if wrong:
        text += "\nDEVIATION in the plan itself. Correct the plan first:\n- " + "\n- ".join(wrong)
    return text


def settle(names):
    """These were put where they belong by a tool that works out places: from now on that is the height they are planned at."""
    plan = desk.now().plan
    for name in names:
        part = plan.parts.get(name) if plan is not None else None
        obj = bpy.context.scene.objects.get(name)
        if part is not None and obj is not None:
            part.bottom, part.on, part.worked_out = float(motion._bounds(obj)[0].z), "", False


@contextlib.contextmanager
def _where_it_begins(names):
    """What moves is planned for where it begins, whatever moment of the film is shown just now."""
    scene = bpy.context.scene
    shown = scene.frame_current
    there = shown != scene.frame_start and any(feedback.goes_along(scene.objects[name]) for name in names if name in scene.objects)
    if there:
        scene.frame_set(scene.frame_start)
    try:
        yield
    finally:
        if there:
            scene.frame_set(shown)


def beside(names):
    """``(sentences about what differs from the plan, names that are as planned)`` among ``names``."""
    plan = desk.now().plan
    wrong, right = [], []
    if plan is not None:
        _adopt(names)
    names = [name for name in names if plan is not None and name in plan.parts]
    with _where_it_begins(names):
        for name in names:
            part = plan.parts[name]
            said = [feedback.sentence(expected, found) for expected in part.wanted() for found, good in [expected.measured()] if not good]
            if said:
                wrong += said
            elif part.wanted():
                right.append(name)
    return wrong, right


def unfinished():
    """``(planned parts that are not in the scene yet, those that are but lack the surface they are to have)``."""
    plan = desk.now().plan
    if plan is None:
        return [], []
    there = {obj.name: obj for obj in bpy.context.scene.objects}
    _adopt(sorted(there))
    missing = [name for name in plan.parts if name not in there]
    bare = [name for name, part in plan.parts.items() if part.material and name in there and there[name].type in {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT'}
            and not any(slot.material for slot in there[name].material_slots)]
    return missing, bare


def faults(present, pieces):
    """
    At the end: planned parts that are missing or differ, by part. ``present`` are the names in the scene, and
    ``pieces`` the (size, bottom) of what was joined into other things, where a part may have gone.
    """
    plan = desk.now().plan
    found = {}
    if plan is None:
        return found
    _adopt(sorted(present))
    for name, part in plan.parts.items():
        if name not in present:
            joined = part.size and any(
                all(feedback.agree(a, b, max(min(1e-3, a * 0.05), a * 0.02), a) for a, b in zip(part.size, size) if a > 0) and
                (part.bottom is None or abs(part.bottom - bottom) < 2e-3) for size, bottom in pieces)
            if not joined:
                found["plan", name] = "{:s} is in your plan but not in the scene. Make it, or change the plan if it became part of " \
                    "something else.".format(one_line(name))
            continue
        wrong = beside([name])[0]
        if wrong:
            found["plan", name] = "Not as planned: {:s}. Correct it, or change the plan if the new measure is better.".format("; ".join(wrong))
    wanted = feedback.written(plan.values)
    with _where_it_begins([expected.thing for expected in wanted]):
        for expected in wanted:
            value, good = expected.measured()
            if not good:
                found["plan", expected.thing, expected.quantity] = "Not as planned: {:s}.".format(feedback.sentence(expected, value))
    return found
