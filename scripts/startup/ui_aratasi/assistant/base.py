# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""What the assistant's tools have in common."""

import contextlib

import bpy
from mathutils import Vector

from .. import stages


class ToolError(Exception):
    pass


def find(name):
    obj = bpy.context.scene.objects.get(name)
    if obj is None:
        objects = bpy.context.scene.objects
        names = ", ".join(o.name for o in objects[:30]) or "nothing"
        if len(objects) > 30:
            names += " and {:d} more".format(len(objects) - 30)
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


def rounded(values):
    return [round(v, 5) for v in values]  # A hundredth of a millimetre.


def one_line(value):
    """Text from a model or a scene, with nothing that could start a new line."""
    return " ".join(str(value).split())


@contextlib.contextmanager
def in_viewport():
    """Run with the 3D view as the place things happen, as most commands expect."""
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(**stages.view3d_override(window)):
        yield window
