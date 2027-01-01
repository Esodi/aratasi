# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The person circles a place in the window, and that place is the one the assistant is told of. Needs ``run.ps1 ... -Window``."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from studio_driver import center, click, drag, has, in_view, io, region, run, shot, until
from ui_aratasi import state
from ui_aratasi.assistant import spot, tools
from ui_aratasi.studio import parts


def rv3d():
    from ui_aratasi.studio import work
    return work.view().region_3d


def on_screen(place):
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    return location_3d_to_region_2d(region(), rv3d(), Vector(place))


def ball():
    with in_view():
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=160, ring_count=80, radius=1.0, location=(0, 0, 0))
        bpy.context.object.name = "Ball"
    view = rv3d()
    view.view_perspective = 'PERSP'
    view.view_rotation = (0.7071068, 0.7071068, 0.0, 0.0)  # From the front.
    view.view_location = (0, 0, 0)
    view.view_distance = 6.0
    view.update()


def marked_points(obj, part):
    group = obj.vertex_groups[part].index
    return np.array([list(v.co) for v in obj.data.vertices if any(g.group == group for g in v.groups)])


def by_hand():
    """Called straight, without the mouse."""
    check("a dot is a spot", spot.kind_of([(100, 100), (102, 101)]) == 'SPOT')
    check("a stroke is a line", spot.kind_of([(100, 100), (140, 120), (200, 160)]) == 'LINE')
    turns = [(200 + 50 * np.cos(a), 200 + 50 * np.sin(a)) for a in np.linspace(0, 2 * np.pi * 0.98, 30)]
    check("a ring is an outline", spot.kind_of(turns) == 'OUTLINE')

    # Circle the middle of the ball, on its near side.
    centre, rim = on_screen((0, -1, 0)), on_screen((0.3, -0.954, 0))
    radius = rim.x - centre.x
    ring = [(centre.x + radius * np.cos(a), centre.y + radius * np.sin(a)) for a in np.linspace(0, 2 * np.pi * 0.99, 40)]
    obj, part, said = spot.marked(region(), rv3d(), ring)
    where = marked_points(obj, part)
    check("what is circled is marked, middle and all", obj.name == "Ball" and len(where) > 100 and where[:, 1].min() < -0.999, "{} {}".format(said, where[:, 1].min()))
    check("and only that, on the side that is seen", where[:, 1].max() < -0.85 and np.abs(where[:, 0]).max() < 0.36 and np.abs(where[:, 2]).max() < 0.36,
          str((where.min(axis=0), where.max(axis=0))))
    check("it waits to be sent", spot.pending == [("Ball", part)])
    words = spot.note()
    check("the request says where", part in words and "Ball" in words and "middle" in words, words)
    text, image, failed = tools.run("mark", {"name": "Ball", "part": part})
    check("and the assistant can look at it", not failed and image is not None, text)

    # A line drawn across.
    spot.forget()
    a, b = on_screen((-0.4, -0.9, 0.3)), on_screen((0.4, -0.9, 0.3))
    line = [(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t) for t in np.linspace(0, 1, 30)]
    obj, part, said = spot.marked(region(), rv3d(), line)
    where = marked_points(obj, part)
    check("a line drawn is a strip", where[:, 0].min() < -0.3 and where[:, 0].max() > 0.3 and np.ptp(where[:, 2]) < 0.3, str((where.min(axis=0), where.max(axis=0))))
    try:
        spot.marked(region(), rv3d(), [(5, 5), (6, 6)])
        check("drawing on nothing says so", False)
    except Exception as ex:
        check("drawing on nothing says so", "nothing is there" in str(ex), ex)
    spot.forget()
    check("forgotten", not spot.pending and not spot.note())


def steps():
    """As the person does it: press the pin, draw with the mouse, let go."""
    yield from until(lambda: has("home.empty"))
    yield from click("home.empty")
    yield 1.0
    ball()
    yield 0.8
    by_hand()
    ball()
    yield 0.8
    yield from click("talk.point")
    yield 0.6
    centre = on_screen((0, -1, 0))
    start = (region().x + centre.x - 40, region().y + centre.y)
    yield from drag(start, (start[0] + 80, start[1]), steps=10)
    yield 0.5
    check("pressing, drawing and letting go marks it", len(spot.pending) == 1, spot.pending)
    if spot.pending:
        where = marked_points(bpy.data.objects["Ball"], spot.pending[0][1])
        check("where the mouse went", where[:, 0].min() < -0.05 and where[:, 0].max() > 0.05 and np.abs(where[:, 2]).max() < 0.2,
              str((where.min(axis=0), where.max(axis=0))))
    shot("point_marked")
    check("it is listed above the box", has("talk.unmark"))
    yield from click("talk.unmark")
    check("and can be taken back", not spot.pending)

    yield from widen()


def column_box():
    return io().zone("talk").box


def widen():
    """The edge of the assistant's column, dragged both ways."""
    was = column_box()[2]
    scale = was / parts.assistant_width()
    x, y = center("talk.width")
    yield from drag((x, y), (x - 200 * scale, y), steps=8)
    yield 0.4
    wider = column_box()[2]
    check("dragging its edge left makes it wider", abs(wider - was - 200 * scale) < 4 * scale, (was, wider))
    check("and it is remembered", state.data["assistant_width"] == parts.assistant_width() > parts.ASSISTANT, state.data["assistant_width"])
    shot("assistant_wide")
    x, y = center("talk.width")
    yield from drag((x, y), (x + 600 * scale, y), steps=8)
    yield 0.4
    check("dragging it right makes it narrower, down to where it can still be used", parts.assistant_width() == parts.NARROWEST, parts.assistant_width())
    shot("assistant_narrow")
    yield from click("talk.width")
    yield 0.4
    check("a click on the edge widens it", parts.assistant_width() > parts.ASSISTANT, parts.assistant_width())
    yield from click("talk.width")
    yield 0.4
    check("and another puts it back", parts.assistant_width() == parts.ASSISTANT, parts.assistant_width())


run(steps)
