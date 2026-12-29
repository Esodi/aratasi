# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""What the assistant's tools have in common."""

import contextlib
import re

import bpy
from mathutils import Vector

from .. import stages


class ToolError(Exception):
    pass


brushed = [False]  # Whether a brush was used since the last undo step. It leaves a step of its own open, which the next one only closes.


_PEOPLE = {**dict.fromkeys(("woman", "lady", "girl", "female", "she", "her"), "WOMAN"), **dict.fromkeys(("man", "guy", "boy", "male", "he", "him"), "MAN"),
           **dict.fromkeys(("person", "figure", "human", "character", "somebody", "someone"), "")}


def meant(name):
    """The name of the object that is meant, also with other capitals or spaces, if there is only one like it."""
    objects = bpy.context.scene.objects
    if not isinstance(name, str) or name in objects:
        return name
    plain = "".join(name.lower().replace("_", " ").split())
    same = [obj.name for obj in objects if "".join(obj.name.lower().replace("_", " ").split()) == plain] if plain else []
    if not same and plain.removeprefix("the") in _PEOPLE:  # "Woman" for the only woman there is, whatever she is called.
        kind = _PEOPLE[plain.removeprefix("the")]
        same = [obj.name for obj in objects if obj.type == 'MESH' and "aratasi_kind" in obj and kind in {"", obj["aratasi_kind"]}]
    return same[0] if len(same) == 1 else name


_COPY = re.compile(r"(.+)\.\d{3,}$")


def families(names):
    """``names`` with the copies of one thing, such as Window.001 to Window.199, told as one: hundreds would hide the rest."""
    found = {}
    for name in names:
        match = _COPY.match(name)
        found.setdefault(match[1] if match else name, []).append(name)
    told = []
    for members in found.values():
        told += members if len(members) < 5 else ["{:s} to {:s} ({:d})".format(members[0], members[-1], len(members))]
    return told


FIRST = "aratasi_first"  # On a collection of copies: the names of what they were copied from.


def expand(names, *, copies_only=False):
    """``names``, with the name of a collection standing for everything in it: hundreds of copies cannot be named one by one."""
    objects, found = bpy.context.scene.objects, []
    for name in names:
        name = meant(name)
        plain = str(name).strip().lower()
        folder = None if name in objects else next(
            (c for c in bpy.context.scene.collection.children_recursive if c.name.lower() == plain and c.all_objects), None)
        if folder is None:
            found.append(name)
            continue
        first = [name for name in str(folder.get(FIRST, "")).split("\n") if name] if copies_only else ()
        members = [obj.name for obj in folder.all_objects if obj.name in objects]
        # Nothing but copies: the first one is not one of them, whatever it is called by now.
        found += [name for name in members if any(name.startswith(one + ".") and name[len(one) + 1:].isdigit() for one in first)] if first else members
    return list(dict.fromkeys(found))


def set_out(obj):
    """The collection of copies that ``obj`` was set out in together with others, or None."""
    return next((folder for folder in obj.users_collection if folder.get(FIRST)), None)


def alike(obj, args):
    """The other copies among which ``obj`` was set out, that show the same shape. What is done to one is done to all."""
    folder = None if args.get("alone") or obj.data is None else set_out(obj)
    return [other for other in folder.objects if other != obj and other.data == obj.data] if folder is not None else []


def find(name):
    obj = bpy.context.scene.objects.get(meant(name))
    if obj is None:
        objects = bpy.context.scene.objects
        there = families(o.name for o in objects)
        names = ", ".join(there[:30]) or "nothing"
        if len(there) > 30:
            names += " and {:d} more".format(len(there) - 30)
        raise ToolError("there is no object called {!r}; the scene has: {:s}".format(name, names))
    return obj


def find_mesh(name):
    obj = find(name)
    if obj.type != 'MESH':
        raise ToolError("{:s} is not a mesh; object.convert makes one from curves and text".format(obj.name))
    return obj


def vector(value, path):
    if len(value) != 3:
        raise ToolError("{:s} needs three numbers".format(path))
    return Vector(value)


def tidy(value):
    """A length without the noise of how numbers are stored: to a hundredth of a millimetre, or four digits of something smaller."""
    if abs(value) >= 0.01:
        return round(value, 5)
    return float("{:.4g}".format(value)) if abs(value) >= 5e-7 else 0.0


def rounded(values):
    return [tidy(v) for v in values]


def figure(value):
    """A length in words, with the seven digits that are stored."""
    return "{:.7g}".format(tidy(value))


def touch(size, most=0.002):
    """
    How far apart things of ``size`` metres may be and still count as touching: two millimetres between furniture, but
    not between the stones of a ring.
    """
    return min(most, size * 0.05)


def one_line(value):
    """Text from a model or a scene, with nothing that could start a new line."""
    return " ".join(str(value).split())


def soft(obj):
    """Whether one walks and drives over it without noticing: grass and flowers."""
    return obj.get("aratasi_plant") in {'GRASS', 'FLOWERS'}


@contextlib.contextmanager
def out_of_sight(objects):
    """
    Without ``objects``, and without grass, so that a ray down finds what they stand on. To go on behind them would not do: a foot and the
    floor meet at the same height, and a ray that starts there misses both.
    """
    view = bpy.context.view_layer
    hidden = [obj for obj in {*objects, *(o for o in view.objects if o is not None and soft(o))} if obj.name in view.objects and not obj.hide_get()]
    active = view.objects.active
    try:
        for obj in hidden:
            obj.hide_set(True)
        view.update()
        yield bpy.context.evaluated_depsgraph_get()
    finally:
        for obj in hidden:
            obj.hide_set(False)
        view.objects.active = active
        view.update()


@contextlib.contextmanager
def in_viewport():
    """Run with the 3D view as the place things happen, as most commands expect."""
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(**stages.view3d_override(window)):
        yield window
